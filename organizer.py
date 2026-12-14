"""本地归档核心：防抖、MD5 去重、安全归档、原路撤销 + 持久化异步飞书队列联动。"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

import yaml

from classifier import NoteClassifier
from feishu_sync import FeishuSyncer, SyncResult
from models import ArchiveRecord, ClassifyResult, ConfirmDecision, PreparedFile
from platform_utils import expand_path
from sync_queue import AsyncFeishuQueue, SyncTask

logger = logging.getLogger("note_sorter")


class NoteOrganizer:
    def __init__(
        self,
        config: dict[str, Any],
        state_dir: Path,
        config_path: Path | None = None,
        on_feishu_synced: Callable[[SyncTask, SyncResult], None] | None = None,
    ):
        self.config = config
        self.config_path = config_path
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._external_feishu_cb = on_feishu_synced
        self._state_lock = threading.Lock()

        self.target_root = expand_path(config.get("target_root", "~/NoteDrop"))
        raw_inbox = str(config.get("inbox_dir") or "").strip()
        self.inbox_dir = expand_path(raw_inbox) if raw_inbox else (self.target_root / ".inbox").resolve()
        self.allowed_exts = {e.lower() for e in config.get("allowed_extensions", [])}
        self.ignore_prefixes = tuple(config.get("ignore_prefixes", ["~$", "."]))
        self.ignore_suffixes = tuple(e.lower() for e in config.get("ignore_suffixes", [".tmp", ".crdownload", ".part"]))
        self.settle_seconds = float(config.get("settle_seconds", 1.5))
        self.ui_cfg = config.get("ui", {})

        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.target_root.mkdir(parents=True, exist_ok=True)

        self.classifier = NoteClassifier(config)
        self.feishu = FeishuSyncer(config, state_dir)
        self.sync_queue = AsyncFeishuQueue(
            self.feishu,
            state_dir,
            on_task_finished=self._on_feishu_task_finished,
        )

        self.history_file = self.state_dir / "history.json"
        self.hashes_file = self.state_dir / "file_hashes.json"
        self.history: list[dict[str, Any]] = self._load_json(self.history_file, [])
        self.hash_index: dict[str, str] = self._load_json(self.hashes_file, {})

        if not self.hash_index:
            self.rebuild_hash_index()

    def start_async_sync(self) -> None:
        if self.feishu.enabled:
            self.sync_queue.start()

    def stop_async_sync(self) -> None:
        self.sync_queue.stop()

    def _on_feishu_task_finished(self, task: SyncTask, res: SyncResult) -> None:
        with self._state_lock:
            updated = False
            for rec in reversed(self.history):
                if rec.get("dest_path") == task.local_path and rec.get("md5") == task.md5:
                    rec["feishu_mode"] = res.mode
                    rec["feishu_ok"] = res.ok
                    rec["feishu_url"] = res.url
                    rec["feishu_msg"] = res.message
                    updated = True
                    break
            if updated:
                self._save_json(self.history_file, self.history)
        if self._external_feishu_cb:
            self._external_feishu_cb(task, res)

    @staticmethod
    def _load_json(path: Path, default: Any) -> Any:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return default
        return default

    def _save_json(self, path: Path, data: Any) -> None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def compute_md5(file_path: Path) -> str:
        h = hashlib.md5()
        with file_path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def rebuild_hash_index(self) -> int:
        index: dict[str, str] = {}
        if self.target_root.exists():
            for p in self.target_root.rglob("*"):
                if not p.is_file():
                    continue
                if "_重复跳过" in p.parts or ".inbox" in p.parts:
                    continue
                if p.suffix.lower() in self.allowed_exts:
                    try:
                        index[self.compute_md5(p)] = str(p)
                    except Exception:
                        continue
        with self._state_lock:
            self.hash_index = index
            self._save_json(self.hashes_file, self.hash_index)
        return len(index)

    def should_handle(self, file_path: Path) -> bool:
        if not file_path.is_file():
            return False
        name = file_path.name
        name_lower = name.lower()
        if any(name.startswith(pre) for pre in self.ignore_prefixes):
            return False
        if any(name_lower.endswith(suf) for suf in self.ignore_suffixes):
            return False
        if file_path.suffix.lower() not in self.allowed_exts:
            return False
        return True

    def wait_until_settled(self, file_path: Path, max_wait: float = 30.0) -> bool:
        deadline = time.time() + max_wait
        last_size = -1
        stable_since = 0.0

        while time.time() < deadline:
            if not file_path.exists():
                return False
            try:
                size = file_path.stat().st_size
                with file_path.open("rb") as f:
                    if size > 0:
                        f.read(1)
            except OSError:
                last_size = -1
                stable_since = 0.0
                time.sleep(0.4)
                continue

            if size == last_size:
                if size > 0 and (time.time() - stable_since >= self.settle_seconds):
                    return True
                if size == 0 and (time.time() - stable_since >= max(1.5, self.settle_seconds)):
                    logger.info("跳过 0 字节空文件: %s", file_path.name)
                    return False
            else:
                last_size = size
                stable_since = time.time()
            time.sleep(0.3)
        return file_path.exists() and file_path.stat().st_size > 0

    def _register_new_course_in_config(self, course_name: str, first_subdir: str) -> None:
        if not self.config_path or not self.config_path.exists():
            return
        try:
            raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
            courses = raw.get("courses", [])
            if any(c.get("folder") == course_name for c in courses):
                return
            clean_topic = course_name.split("-", 1)[-1] if "-" in course_name else course_name
            # 优先继承用户现有 config.yaml 中的子目录风格，否则使用通用默认分层
            default_subdirs = {
                "exam_notes": "01-笔记与总结",
                "slides": "02-文档与资料",
                "homework": "03-实践与报告",
                "drafts": "99-历史草稿",
                "default": first_subdir or "01-笔记与总结",
            }
            for existing_c in courses:
                ex_subs = existing_c.get("subdirs") or {}
                if any(str(v).strip() for v in ex_subs.values()):
                    default_subdirs = dict(ex_subs)
                    if first_subdir:
                        default_subdirs["default"] = first_subdir
                    break

            courses.append(
                {
                    "folder": course_name,
                    "description": f"{clean_topic}相关笔记、资料与报告",
                    "subdirs": default_subdirs,
                    "filename_keywords": [clean_topic],
                    "content_keywords": [clean_topic],
                }
            )
            raw["courses"] = courses
            self.config_path.write_text(
                yaml.safe_dump(raw, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            self.config = raw
            self.classifier = NoteClassifier(raw)
            logger.info("已将新课程写入配置文件: %s", course_name)
        except Exception as exc:
            logger.warning("写入新课程到配置文件失败: %s", exc)

    def _handle_duplicate_if_needed(self, file_path: Path, file_md5: str) -> ArchiveRecord | None:
        with self._state_lock:
            existing = self.hash_index.get(file_md5)
        if existing and Path(existing).exists():
            dup_dir = self.target_root / "_重复跳过"
            dup_dir.mkdir(parents=True, exist_ok=True)
            dup_dest = self._unique_dest(dup_dir, file_path.name)
            shutil.move(str(file_path), str(dup_dest))
            rec = ArchiveRecord(
                timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                filename=file_path.name,
                original_filename=file_path.name,
                source_path=str(file_path),
                dest_path=str(dup_dest),
                rel_dir="_重复跳过",
                course="重复文件",
                doc_type="重复副本",
                reason=f"与现有文件完全相同: {existing}",
                md5=file_md5,
                status="duplicate",
                feishu_mode="skipped",
                feishu_ok=True,
                feishu_msg="本地已存在完全一致的副本",
            )
            self._append_history(rec)
            logger.info("重复跳过: %s -> %s", file_path.name, dup_dest)
            return rec
        return None

    def commit_prepared(
        self,
        item: PreparedFile,
        decision: ConfirmDecision,
        async_feishu: bool = True,
    ) -> ArchiveRecord:
        file_path = item.file_path
        cls = item.cls
        file_md5 = item.md5

        if not decision.confirmed:
            logger.info("用户取消归档，保留原文件: %s", file_path.name)
            return ArchiveRecord(
                timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                filename=file_path.name,
                original_filename=file_path.name,
                source_path=str(file_path),
                dest_path=str(file_path),
                rel_dir="",
                course=cls.course,
                doc_type=cls.doc_type,
                reason="用户选择暂不处理",
                md5=file_md5,
                status="cancelled",
            )

        if decision.create_new_course and decision.course != "00-待确认":
            self._register_new_course_in_config(decision.course, decision.subdir)

        rel_dir = f"{decision.course}/{decision.subdir}" if decision.subdir else decision.course
        dest_dir = self.target_root / Path(rel_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = self._unique_dest(dest_dir, decision.filename)

        shutil.move(str(file_path), str(dest_path))
        with self._state_lock:
            self.hash_index[file_md5] = str(dest_path)
            self._save_json(self.hashes_file, self.hash_index)

        if not self.feishu.enabled:
            fs_mode, fs_ok, fs_url, fs_msg = "disabled", True, "", "飞书联动未开启"
        elif async_feishu:
            self.sync_queue.enqueue(dest_path, rel_dir, file_md5)
            fs_mode, fs_ok, fs_url, fs_msg = "queued", True, "", "已入后台队列，正在同步飞书..."
        else:
            sync_res = self.feishu.sync_file(dest_path, rel_dir, file_md5)
            fs_mode, fs_ok, fs_url, fs_msg = sync_res.mode, sync_res.ok, sync_res.url, sync_res.message

        rec = ArchiveRecord(
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            filename=dest_path.name,
            original_filename=file_path.name,
            source_path=str(file_path),
            dest_path=str(dest_path),
            rel_dir=rel_dir,
            course=decision.course,
            doc_type=cls.doc_type,
            reason=cls.reason,
            md5=file_md5,
            status="archived",
            feishu_mode=fs_mode,
            feishu_ok=fs_ok,
            feishu_url=fs_url,
            feishu_msg=fs_msg,
        )
        self._append_history(rec)
        logger.info(
            "本地归档完成: %s -> %s/%s (%s) | 飞书: %s",
            file_path.name,
            rel_dir,
            dest_path.name,
            cls.doc_type,
            fs_msg,
        )
        return rec

    def scan_inbox_headless(self, async_feishu: bool = False) -> list[ArchiveRecord]:
        """无界面命令行批量扫描归档（用于 --once）。"""
        if not self.inbox_dir.exists():
            return []
        files = [
            p
            for p in sorted(self.inbox_dir.iterdir(), key=lambda x: x.stat().st_mtime if x.exists() else 0)
            if p.is_file() and self.should_handle(p)
        ]
        records: list[ArchiveRecord] = []
        seen_md5: set[str] = set()
        for fp in files:
            if not self.wait_until_settled(fp):
                continue
            md5 = self.compute_md5(fp)
            if md5 in seen_md5:
                dup_dir = self.target_root / "_重复跳过"
                dup_dir.mkdir(parents=True, exist_ok=True)
                dup_dest = self._unique_dest(dup_dir, fp.name)
                shutil.move(str(fp), str(dup_dest))
                continue
            dup_rec = self._handle_duplicate_if_needed(fp, md5)
            if dup_rec:
                records.append(dup_rec)
                continue
            seen_md5.add(md5)
            cls: ClassifyResult = self.classifier.classify(fp)
            if cls.is_new_course and self.ui_cfg.get("require_manual_confirm_for_new_course", True):
                dec = ConfirmDecision(True, "00-待确认", "", cls.suggested_filename, False)
            else:
                dec = ConfirmDecision(True, cls.course, cls.subdir, cls.suggested_filename, cls.is_new_course)
            records.append(self.commit_prepared(PreparedFile(fp, md5, cls), dec, async_feishu=async_feishu))
        return records

    def enqueue_existing_library(self, skip_drafts: bool = True) -> dict[str, int]:
        stats = {"queued": 0, "already_synced": 0}
        if not self.target_root.exists():
            return stats
        for p in sorted(self.target_root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in self.allowed_exts:
                continue
            rel = p.relative_to(self.target_root)
            if any(part in ("_重复跳过", "00-待确认", ".inbox") for part in rel.parts):
                continue
            if skip_drafts and "99-历史草稿版本" in rel.parts:
                continue
            rel_dir = str(rel.parent).replace("\\", "/")
            if rel_dir == ".":
                rel_dir = ""
            md5 = self.compute_md5(p)
            sync_key = f"{rel_dir}/{p.name}"
            prev = self.feishu.synced_files.get(sync_key)
            if prev and prev.get("md5") == md5:
                stats["already_synced"] += 1
                continue
            self.sync_queue.enqueue(p, rel_dir, md5)
            stats["queued"] += 1
        return stats

    def sync_existing_library(self, skip_drafts: bool = True) -> dict[str, int]:
        stats = {"synced": 0, "skipped": 0, "failed": 0}
        if not self.target_root.exists():
            return stats
        for p in sorted(self.target_root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in self.allowed_exts:
                continue
            rel = p.relative_to(self.target_root)
            if any(part in ("_重复跳过", "00-待确认", ".inbox") for part in rel.parts):
                continue
            if skip_drafts and "99-历史草稿版本" in rel.parts:
                continue
            rel_dir = str(rel.parent).replace("\\", "/")
            if rel_dir == ".":
                rel_dir = ""
            md5 = self.compute_md5(p)
            res = self.feishu.sync_file(p, rel_dir, md5)
            if res.ok and res.mode == "skipped":
                stats["skipped"] += 1
            elif res.ok:
                stats["synced"] += 1
            else:
                stats["failed"] += 1
        return stats

    def undo_last(self) -> tuple[bool, str]:
        with self._state_lock:
            for rec in reversed(self.history):
                if rec.get("status") not in ("archived", "duplicate"):
                    continue
                dest = Path(rec["dest_path"])
                if not dest.exists():
                    return False, f"目标文件已不存在，无法撤销: {dest.name}"
                restore_name = rec.get("original_filename") or dest.name
                orig_parent = Path(rec.get("source_path", "")).parent if rec.get("source_path") else self.inbox_dir
                target_parent = orig_parent if orig_parent.exists() else self.inbox_dir
                restore_path = self._unique_dest(target_parent, restore_name)
                shutil.move(str(dest), str(restore_path))
                self.sync_queue.cancel_by_path(str(dest))
                rec["status"] = "undone"
                md5 = rec.get("md5", "")
                if md5 and self.hash_index.get(md5) == str(dest):
                    del self.hash_index[md5]
                    self._save_json(self.hashes_file, self.hash_index)
                self._save_json(self.history_file, self.history)
                return True, f"已撤销归档并原路退回: {restore_path}"
        return False, "没有可撤销的归档记录"

    @staticmethod
    def _unique_dest(dest_dir: Path, filename: str) -> Path:
        candidate = dest_dir / filename
        if not candidate.exists():
            return candidate
        stem = candidate.stem
        ext = candidate.suffix
        idx = 2
        while (dest_dir / f"{stem}_{idx}{ext}").exists():
            idx += 1
        return dest_dir / f"{stem}_{idx}{ext}"

    def _append_history(self, rec: ArchiveRecord) -> None:
        with self._state_lock:
            self.history.append(asdict(rec))
            if len(self.history) > 500:
                self.history = self.history[-500:]
            self._save_json(self.history_file, self.history)
