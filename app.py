"""NoteDrop AI（学习笔记 AI 投递箱）主程序入口。

支持：
- 深色毛玻璃 PyQt6 常驻桌面小组件（拖拽单文件 / 批量文件 / 文件夹）
- 本地 Ollama 多模态模型（如 qwen2.5 + qwen2.5vl）、云端 OpenAI 兼容 API、纯本地规则三模式
- 单文件 5 秒轻确认弹窗 + 批量总览确认表（新课程必人工确认）
- 持久化异步飞书云空间队列（Word/MD 自动转飞书在线文档，断网自动重试）
- 首次运行图形配置向导 + --doctor 环境诊断
"""
from __future__ import annotations

import argparse
import gc
import logging
from logging.handlers import RotatingFileHandler
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

import requests
import yaml
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from feishu_sync import SyncResult
from models import ArchiveRecord, ConfirmDecision, PreparedFile
from organizer import NoteOrganizer
from platform_utils import (
    SingleInstanceLock,
    get_system_summary,
    open_in_file_manager,
    send_desktop_notification,
)
from sync_queue import SyncTask

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.yaml"
EXAMPLE_CONFIG_PATH = APP_DIR / "config.example.yaml"
STATE_DIR = APP_DIR / "state"
LOG_PATH = STATE_DIR / "note_sorter.log"

STATE_DIR.mkdir(parents=True, exist_ok=True)
_log_handlers: list[logging.Handler] = [
    RotatingFileHandler(LOG_PATH, maxBytes=2 * 1024 * 1024, backupCount=2, encoding="utf-8")
]
if sys.stdout is not None:
    _log_handlers.append(logging.StreamHandler(sys.stdout))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=_log_handlers,
)
logger = logging.getLogger("note_sorter")


def _load_template_config() -> dict[str, Any]:
    if EXAMPLE_CONFIG_PATH.exists():
        with EXAMPLE_CONFIG_PATH.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {
        "target_root": str(Path.home() / "NoteDrop"),
        "inbox_dir": "",
        "allowed_extensions": [".pdf", ".doc", ".docx", ".ppt", ".pptx", ".md", ".txt", ".png", ".jpg", ".jpeg", ".webp"],
        "ui": {"confirm_popup": True, "auto_confirm_seconds": 5, "require_manual_confirm_for_new_course": True, "auto_rename": True},
        "ai": {"enabled": True, "provider": "ollama", "ollama_url": "http://127.0.0.1:11434", "model": "qwen2.5:3b", "vision_model": "qwen2.5vl:3b", "keep_alive": "2m"},
        "feishu": {"enabled": False, "root_folder_name": "NoteDrop资料库", "convert_to_docx": [".docx", ".doc", ".md", ".txt"], "upload_raw": [".pdf", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".webp"]},
        "courses": [],
    }


def load_config(create_if_missing: bool = False) -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        tmpl = _load_template_config()
        if create_if_missing:
            CONFIG_PATH.write_text(yaml.safe_dump(tmpl, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return tmpl
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_wizard_overrides(base_cfg: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    cfg = dict(base_cfg)
    cfg["target_root"] = overrides["target_root"]
    cfg["inbox_dir"] = overrides.get("inbox_dir", "")
    ai_cfg = dict(cfg.get("ai") or {})
    ai_cfg.update(overrides.get("ai") or {})
    cfg["ai"] = ai_cfg
    fs_cfg = dict(cfg.get("feishu") or {})
    fs_cfg.update(overrides.get("feishu") or {})
    cfg["feishu"] = fs_cfg
    CONFIG_PATH.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return cfg


def list_ollama_models(base_url: str = "http://127.0.0.1:11434") -> list[str]:
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/api/tags", proxies={"http": None, "https": None}, timeout=2)
        resp.raise_for_status()
        return [str(m.get("name", "")) for m in resp.json().get("models", []) if m.get("name")]
    except Exception:
        return []


def check_ai_ready(cfg: dict[str, Any]) -> tuple[bool, str]:
    ai = cfg.get("ai", {})
    provider = str(ai.get("provider", "ollama")).lower()
    if not ai.get("enabled", True) or provider == "rules_only":
        return True, "纯本地规则模式（0 显存占用）"

    if provider == "openai_compatible":
        env_name = str(ai.get("api_key_env", "OPENAI_API_KEY"))
        has_key = bool(os.environ.get(env_name, "").strip() or str(ai.get("api_key", "")).strip())
        model = str(ai.get("model", "deepseek-chat"))
        if has_key:
            return True, f"云端 API 就绪 ({model})"
        return False, f"缺少云端 API Key（请设置环境变量 {env_name}）"

    base_url = str(ai.get("ollama_url", "http://127.0.0.1:11434")).rstrip("/")
    model = str(ai.get("model", "qwen2.5:7b"))
    vision_model = str(ai.get("vision_model", "")).strip()
    try:
        resp = requests.get(f"{base_url}/api/tags", proxies={"http": None, "https": None}, timeout=3)
        resp.raise_for_status()
        names = [m.get("name", "") for m in resp.json().get("models", [])]
        has_text = any(n == model or n.startswith(f"{model}:") for n in names)
        has_vision = bool(vision_model) and any(n == vision_model or n.startswith(f"{vision_model}:") for n in names)
        if has_text and has_vision:
            return True, f"文本 {model} + 视觉 {vision_model} 均就绪"
        if has_text and not vision_model:
            return True, f"本地文本模型 {model} 就绪"
        if has_text:
            return True, f"文本 {model} 就绪（视觉 {vision_model} 未安装）"
        return False, f"Ollama 运行中，但未找到模型 {model}"
    except Exception as exc:
        return False, f"Ollama 未启动 ({exc})"


def get_ai_runtime_state(cfg: dict[str, Any]) -> str:
    ai = cfg.get("ai", {})
    provider = str(ai.get("provider", "ollama")).lower()
    if not ai.get("enabled", True) or provider == "rules_only":
        return "纯 CPU 关键词匹配，几乎零资源占用"
    if provider == "openai_compatible":
        return f"云端推理端点：{ai.get('api_base_url', '')}（本地 0 显存占用）"

    base_url = str(ai.get("ollama_url", "http://127.0.0.1:11434")).rstrip("/")
    try:
        resp = requests.get(f"{base_url}/api/ps", proxies={"http": None, "https": None}, timeout=2)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        if not models:
            return "当前待机（0 显存占用，丢文件时自动按需唤醒）"
        m = models[0]
        vram_gb = (m.get("size_vram") or 0) / (1024**3)
        if vram_gb > 0.1:
            return f"已热加载在 GPU 显存（约 {vram_gb:.1f} GB，2分钟无操作自动释放）"
        return "当前在 CPU 内存中运行（2分钟无操作自动释放）"
    except Exception:
        return "未能读取模型运行时状态"


class InboxEventHandler(FileSystemEventHandler):
    def __init__(self, on_file_detected: Any, inbox_dir: Path):
        self.on_file_detected = on_file_detected
        self.inbox_dir = inbox_dir.resolve()

    def _emit(self, path_str: str) -> None:
        p = Path(path_str)
        try:
            if p.parent.resolve() != self.inbox_dir:
                return
        except Exception:
            return
        self.on_file_detected(p)

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._emit(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self._emit(event.dest_path)


def run_desktop_qt_app(force_setup: bool = False) -> None:
    from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
    from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from ui_qt import (
        BatchConfirmDialog,
        DARK_DIALOG_QSS,
        DropzoneWidget,
        SetupWizardDialog,
        SingleConfirmDialog,
        StatusDialog,
        create_app_icon,
    )

    class Bridge(QObject):
        inbox_file_arrived = pyqtSignal(str)
        feishu_task_done = pyqtSignal(object, object)
        status_ready = pyqtSignal(dict)

    class AnalyzeWorker(QThread):
        progress = pyqtSignal(int, int, str)
        finished_batch = pyqtSignal(list, list)

        def __init__(self, organizer: NoteOrganizer, paths: list[Path]):
            super().__init__()
            self.organizer = organizer
            self.paths = paths

        def run(self) -> None:
            prepared: list[PreparedFile] = []
            dups: list[ArchiveRecord] = []
            ready: list[tuple[Path, str]] = []
            seen_md5: set[str] = set()

            for fp in self.paths:
                if not fp.exists() or not self.organizer.should_handle(fp):
                    continue
                if not self.organizer.wait_until_settled(fp):
                    continue
                md5 = self.organizer.compute_md5(fp)
                if md5 in seen_md5:
                    dup_dir = self.organizer.target_root / "_重复跳过"
                    dup_dir.mkdir(parents=True, exist_ok=True)
                    dup_dest = self.organizer._unique_dest(dup_dir, fp.name)
                    shutil.move(str(fp), str(dup_dest))
                    dups.append(
                        ArchiveRecord(
                            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                            filename=fp.name,
                            original_filename=fp.name,
                            source_path=str(fp),
                            dest_path=str(dup_dest),
                            rel_dir="_重复跳过",
                            course="重复文件",
                            doc_type="重复副本",
                            reason="与同批另一文件完全相同",
                            md5=md5,
                            status="duplicate",
                            feishu_mode="skipped",
                            feishu_ok=True,
                            feishu_msg="同批重复副本",
                        )
                    )
                    continue
                dup_rec = self.organizer._handle_duplicate_if_needed(fp, md5)
                if dup_rec:
                    dups.append(dup_rec)
                    continue
                seen_md5.add(md5)
                ready.append((fp, md5))

            total = len(ready)
            for idx, (fp, md5) in enumerate(ready, start=1):
                self.progress.emit(idx, total, fp.name)
                cls = self.organizer.classifier.classify(fp)
                prepared.append(PreparedFile(file_path=fp, md5=md5, cls=cls))

            gc.collect()
            self.finished_batch.emit(prepared, dups)

    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    app_icon = create_app_icon()
    qt_app.setWindowIcon(app_icon)

    # 首次运行（无 config.yaml）或显式指定 --setup 时弹出深色图形配置向导
    if force_setup or not CONFIG_PATH.exists():
        detected = list_ollama_models()
        existing_cfg = load_config(create_if_missing=False) if CONFIG_PATH.exists() else None
        wiz = SetupWizardDialog(detected_ollama_models=detected, current_config=existing_cfg)
        if wiz.exec() != wiz.DialogCode.Accepted:
            if not CONFIG_PATH.exists():
                sys.exit(0)
        else:
            base_cfg = existing_cfg if existing_cfg is not None else _load_template_config()
            save_wizard_overrides(base_cfg, wiz.build_overrides())

    config = load_config(create_if_missing=True)
    bridge = Bridge()

    organizer = NoteOrganizer(
        config,
        STATE_DIR,
        CONFIG_PATH,
        on_feishu_synced=lambda task, res: bridge.feishu_task_done.emit(task, res),
    )
    organizer.start_async_sync()

    pending_paths: dict[str, Path] = {}
    active_worker: dict[str, AnalyzeWorker | None] = {"worker": None}

    # 按需脉冲定时器：仅在异步队列有任务时运行，空闲时完全停止（0% 后台 CPU）
    pulse_timer = QTimer()
    pulse_timer.setInterval(3000)

    def refresh_widget_idle_status() -> None:
        if active_worker["worker"] is not None:
            return
        q = organizer.sync_queue.get_stats()
        inflight = q["uploading"] + q["pending"]
        if inflight > 0:
            widget.set_status(f"☁ 飞书队列同步中（剩余 {inflight} 份）", "#38BDF8")
            if not pulse_timer.isActive():
                pulse_timer.start()
        elif q["failed"] > 0:
            widget.set_status(f"⚠ {q['failed']} 份飞书同步失败（右键可重试）", "#FB923C")
            pulse_timer.stop()
        else:
            fs_label = "飞书已连接" if organizer.feishu.enabled else "纯本地模式"
            widget.set_status(f"✓ AI 引擎就绪 · {fs_label}", "#10B981")
            pulse_timer.stop()

    pulse_timer.timeout.connect(refresh_widget_idle_status)

    def start_next_batch() -> None:
        if active_worker["worker"] is not None or not pending_paths:
            return
        batch = list(pending_paths.values())
        pending_paths.clear()

        widget.set_status(f"⚡ 准备读取 {len(batch)} 份文件...", "#38BDF8", progress=(0, len(batch)))
        worker = AnalyzeWorker(organizer, batch)
        active_worker["worker"] = worker

        def on_prog(cur: int, total: int, name: str) -> None:
            short = name if len(name) <= 18 else name[:16] + "…"
            widget.set_status(f"⚡ AI 分析 ({cur}/{total})：{short}", "#38BDF8", progress=(cur, total))

        def on_done(prepared: list[PreparedFile], dups: list[ArchiveRecord]) -> None:
            active_worker["worker"] = None
            refresh_widget_idle_status()

            if dups and not prepared:
                widget.set_status(f"跳过 {len(dups)} 份完全重复的文件", "#FACC15")
                send_desktop_notification("跳过重复笔记", f"{dups[0].filename} 等 {len(dups)} 份已移至 _重复跳过")
                QTimer.singleShot(3500, refresh_widget_idle_status)
                if pending_paths:
                    batch_timer.start(300)
                return

            if not prepared:
                if pending_paths:
                    batch_timer.start(300)
                return

            catalog = organizer.classifier.list_existing_courses()
            archived_cnt = 0
            popup_enabled = bool(organizer.ui_cfg.get("confirm_popup", True))
            req_manual_new = bool(organizer.ui_cfg.get("require_manual_confirm_for_new_course", True))

            if len(prepared) == 1:
                item = prepared[0]
                need_popup = popup_enabled or (item.cls.is_new_course and req_manual_new) or item.cls.is_uncertain
                if need_popup:
                    dlg = SingleConfirmDialog(
                        file_path=item.file_path,
                        cls=item.cls,
                        catalog=catalog,
                        auto_confirm_seconds=int(organizer.ui_cfg.get("auto_confirm_seconds", 5)),
                        require_manual_for_new=req_manual_new,
                    )
                    accepted = dlg.exec() == dlg.DialogCode.Accepted
                    dec = dlg.get_decision(accepted)
                else:
                    dec = ConfirmDecision(
                        confirmed=True,
                        course=item.cls.course,
                        subdir=item.cls.subdir,
                        filename=item.cls.suggested_filename,
                        create_new_course=item.cls.is_new_course,
                    )
                rec = organizer.commit_prepared(item, dec, async_feishu=True)
                if rec.status == "archived":
                    archived_cnt = 1
            else:
                need_batch_popup = popup_enabled or any(
                    (p.cls.is_new_course and req_manual_new) or p.cls.is_uncertain for p in prepared
                )
                if need_batch_popup:
                    items_for_dlg = [(p.file_path, p.cls) for p in prepared]
                    prep_map = {p.file_path: p for p in prepared}
                    dlg = BatchConfirmDialog(items_for_dlg, catalog)
                    accepted = dlg.exec() == dlg.DialogCode.Accepted
                    decisions = dlg.get_decisions(accepted)
                    for fp, dec in decisions:
                        if fp.exists():
                            rec = organizer.commit_prepared(prep_map[fp], dec, async_feishu=True)
                            if rec.status == "archived":
                                archived_cnt += 1
                else:
                    for item in prepared:
                        if item.file_path.exists():
                            dec = ConfirmDecision(
                                confirmed=True,
                                course=item.cls.course,
                                subdir=item.cls.subdir,
                                filename=item.cls.suggested_filename,
                                create_new_course=item.cls.is_new_course,
                            )
                            rec = organizer.commit_prepared(item, dec, async_feishu=True)
                            if rec.status == "archived":
                                archived_cnt += 1

            if archived_cnt > 0:
                if organizer.feishu.enabled:
                    widget.set_status(f"✓ 已归档 {archived_cnt} 份 · 飞书后台同步中...", "#38BDF8")
                    pulse_timer.start()
                else:
                    widget.set_status(f"✓ 已本地归档 {archived_cnt} 份", "#10B981")
                QTimer.singleShot(1500, refresh_widget_idle_status)
            else:
                refresh_widget_idle_status()

            if pending_paths:
                batch_timer.start(300)

        worker.progress.connect(on_prog)
        worker.finished_batch.connect(on_done)
        worker.start()

    batch_timer = QTimer()
    batch_timer.setSingleShot(True)
    batch_timer.timeout.connect(start_next_batch)

    def enqueue_paths(paths: list[str]) -> None:
        added = 0
        for s in paths:
            p = Path(s)
            if p.is_file() and organizer.should_handle(p):
                pending_paths[str(p).lower()] = p
                added += 1
        if added > 0:
            batch_timer.start(600)

    def on_show_status() -> None:
        widget.set_status("正在检查 AI 模型与飞书状态...", "#38BDF8")

        def _bg() -> None:
            ol_ok, ol_msg = check_ai_ready(organizer.config)
            gpu_state = get_ai_runtime_state(organizer.config) if ol_ok else "模型未就绪"
            if organizer.feishu.enabled:
                fs_ok, fs_msg = organizer.feishu.check_user_ready(force=True)
            else:
                fs_ok, fs_msg = True, "飞书联动未开启（可在 config.yaml 中开启）"
            payload = {
                "ol_ok": ol_ok,
                "ol_msg": ol_msg,
                "gpu_state": gpu_state,
                "fs_ok": fs_ok,
                "fs_msg": fs_msg,
                "q_stats": organizer.sync_queue.get_stats(),
                "last_rec": organizer.history[-1] if organizer.history else None,
            }
            bridge.status_ready.emit(payload)

        threading.Thread(target=_bg, daemon=True).start()

    def show_status_popup(info: dict[str, Any]) -> None:
        refresh_widget_idle_status()
        dlg = StatusDialog(
            inbox_dir=str(organizer.inbox_dir),
            target_root=str(organizer.target_root),
            indexed_count=len(organizer.hash_index),
            ollama_ok=info["ol_ok"],
            ollama_msg=info["ol_msg"],
            gpu_state=info["gpu_state"],
            feishu_ok=info["fs_ok"],
            feishu_msg=info["fs_msg"],
            queue_stats=info["q_stats"],
            last_record=info["last_rec"],
        )
        dlg.exec()

    def on_undo() -> None:
        ok, msg = organizer.undo_last()
        widget.set_status("↩ 已撤销上一次归档" if ok else "没有可撤销记录", "#FACC15" if ok else "#94A3B8")
        send_desktop_notification("撤销归档" if ok else "无法撤销", msg)
        QTimer.singleShot(3000, refresh_widget_idle_status)

    def on_sync_existing() -> None:
        if not organizer.feishu.enabled:
            widget.set_status("飞书联动未开启（请先在 config.yaml 开启）", "#FACC15")
            QTimer.singleShot(3000, refresh_widget_idle_status)
            return

        def _bg() -> None:
            stats = organizer.enqueue_existing_library(skip_drafts=True)
            send_desktop_notification(
                "存量笔记已加入飞书队列",
                f"新增入队 {stats['queued']} 份，已同步跳过 {stats['already_synced']} 份",
            )

        threading.Thread(target=_bg, daemon=True).start()
        pulse_timer.start()
        QTimer.singleShot(800, refresh_widget_idle_status)

    def on_retry_feishu() -> None:
        cnt = organizer.sync_queue.retry_all_failed_now()
        if cnt:
            widget.set_status(f"🔄 正在重试 {cnt} 份飞书同步...", "#38BDF8")
            pulse_timer.start()
        else:
            widget.set_status("✓ 当前没有失败的飞书任务", "#10B981")
            QTimer.singleShot(2500, refresh_widget_idle_status)

    observer = Observer()

    def on_reload_config() -> None:
        nonlocal config, organizer, observer
        try:
            new_cfg = load_config(create_if_missing=False)
            if not isinstance(new_cfg, dict):
                raise ValueError("config.yaml 内容为空或格式不正确")
        except Exception as exc:
            logger.warning("重载配置失败: %s", exc)
            widget.set_status("⚠ config.yaml 语法有误，未重载", "#FB923C")
            QTimer.singleShot(3500, refresh_widget_idle_status)
            return

        organizer.stop_async_sync()
        observer.stop()
        observer.join(timeout=2)
        config = new_cfg
        organizer = NoteOrganizer(
            config,
            STATE_DIR,
            CONFIG_PATH,
            on_feishu_synced=lambda task, res: bridge.feishu_task_done.emit(task, res),
        )
        organizer.start_async_sync()
        widget.allowed_exts = organizer.allowed_exts
        widget.drop_area.allowed_exts = organizer.allowed_exts
        observer = Observer()
        observer.schedule(InboxEventHandler(lambda p: bridge.inbox_file_arrived.emit(str(p)), organizer.inbox_dir), str(organizer.inbox_dir), recursive=False)
        observer.start()
        widget.set_status("✓ 配置已热重载生效", "#10B981")
        QTimer.singleShot(2500, refresh_widget_idle_status)

    def on_open_wizard() -> None:
        detected = list_ollama_models(str(config.get("ai", {}).get("ollama_url", "http://127.0.0.1:11434")))
        wiz = SetupWizardDialog(detected_ollama_models=detected, current_config=config)
        if wiz.exec() == wiz.DialogCode.Accepted:
            save_wizard_overrides(config, wiz.build_overrides())
            on_reload_config()

    def on_quit() -> None:
        pulse_timer.stop()
        organizer.stop_async_sync()
        observer.stop()
        observer.join(timeout=2)
        tray.hide()
        qt_app.quit()

    widget = DropzoneWidget(
        allowed_exts=organizer.allowed_exts,
        state_dir=STATE_DIR,
        on_open_library=lambda: open_in_file_manager(organizer.target_root),
        on_show_status=on_show_status,
        on_undo=on_undo,
        on_sync_existing=on_sync_existing,
        on_retry_feishu=on_retry_feishu,
        on_edit_config=lambda: open_in_file_manager(CONFIG_PATH),
        on_reload_config=on_reload_config,
        on_open_log=lambda: open_in_file_manager(LOG_PATH),
        on_quit=on_quit,
        on_open_wizard=on_open_wizard,
    )
    widget.files_received.connect(enqueue_paths)

    tray = QSystemTrayIcon(app_icon, qt_app)
    tray.setToolTip("NoteDrop AI · 桌面 AI 投递箱")
    tray_menu = QMenu()
    tray_menu.setStyleSheet(DARK_DIALOG_QSS)

    def show_and_raise_widget() -> None:
        widget.show()
        widget.raise_()
        widget.activateWindow()

    tray_menu.addAction("✨ 显示/唤出桌面投递小组件", show_and_raise_widget)
    tray_menu.addAction("📂 打开本地资料库", lambda: open_in_file_manager(organizer.target_root))
    tray_menu.addSeparator()
    tray_menu.addAction("↩️ 撤销上一次归档", on_undo)
    tray_menu.addAction("☁️ 补传存量文件到飞书队列", on_sync_existing)
    tray_menu.addAction("🔄 立即重试失败的飞书任务", on_retry_feishu)
    tray_menu.addAction("📊 检查 AI 模型与飞书状态", on_show_status)
    tray_menu.addSeparator()
    tray_menu.addAction("🧭 更改存放目录 / AI 设置", on_open_wizard)
    tray_menu.addAction("⚙️ 编辑分类规则 (config.yaml)", lambda: open_in_file_manager(CONFIG_PATH))
    tray_menu.addAction("📋 查看运行日志", lambda: open_in_file_manager(LOG_PATH))
    tray_menu.addAction("♻️ 重载配置", on_reload_config)
    tray_menu.addSeparator()
    tray_menu.addAction("退出", on_quit)
    tray.setContextMenu(tray_menu)

    def on_tray_activated(reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            show_and_raise_widget()

    tray.activated.connect(on_tray_activated)
    tray.show()

    bridge.inbox_file_arrived.connect(lambda p: enqueue_paths([p]))
    bridge.status_ready.connect(show_status_popup)

    def on_feishu_done_ui(task: SyncTask, res: SyncResult) -> None:
        refresh_widget_idle_status()
        if res.ok and res.mode in ("docx_import", "raw_upload"):
            label = "已转为飞书在线文档" if res.mode == "docx_import" else "已上传到飞书云空间"
            send_desktop_notification(
                "飞书同步完成",
                f"{task.filename}\n{label}",
                folder_to_open=str(Path(task.local_path).parent),
                url_to_open=res.url,
            )

    bridge.feishu_task_done.connect(on_feishu_done_ui)

    handler = InboxEventHandler(lambda p: bridge.inbox_file_arrived.emit(str(p)), organizer.inbox_dir)
    observer.schedule(handler, str(organizer.inbox_dir), recursive=False)
    observer.start()

    backlog = [str(p) for p in sorted(organizer.inbox_dir.iterdir()) if p.is_file() and organizer.should_handle(p)]
    if backlog:
        enqueue_paths(backlog)

    widget.show()
    refresh_widget_idle_status()
    ai_ok, ai_msg = check_ai_ready(config)
    logger.info("NoteDrop AI 桌面小组件已启动 (%s | target=%s)", ai_msg, organizer.target_root)
    sys.exit(qt_app.exec())


def run_doctor(cfg: dict[str, Any]) -> None:
    sys_info = get_system_summary()
    print("=== NoteDrop AI 环境自检 (--doctor) ===")
    print(f"OS / Arch : {sys_info['os']} ({sys_info['arch']})")
    print(f"Python    : {sys_info['python']}")
    for pkg in ("PyQt6", "yaml", "requests", "watchdog", "pymupdf", "docx", "PIL"):
        try:
            __import__(pkg)
            print(f"Dep {pkg:<10}: OK")
        except Exception as exc:
            print(f"Dep {pkg:<10}: MISSING ({exc})")

    ai_ok, ai_msg = check_ai_ready(cfg)
    rt_state = get_ai_runtime_state(cfg)
    if not CONFIG_PATH.exists():
        print(f"Config    : 未初始化（首次启动桌面小组件时将自动弹出图形配置向导自定义存放路径与 AI 引擎）")
        print(f"AI Engine : {'OK' if ai_ok else 'INFO'} - {ai_msg}")
        print(f"AI Runtime: {rt_state}")
        print("Feishu    : 未配置（可在首次向导或 config.yaml 中按需开启）")
        return

    org = NoteOrganizer(cfg, STATE_DIR, CONFIG_PATH)
    print(f"Config    : {CONFIG_PATH} (exists=True)")
    print(f"Target    : {org.target_root}")
    print(f"Inbox     : {org.inbox_dir}")
    print(f"Indexed   : {len(org.hash_index)} files")
    print(f"AI Engine : {'OK' if ai_ok else 'WARN'} - {ai_msg}")
    print(f"AI Runtime: {rt_state}")
    if org.feishu.enabled:
        fs_ok, fs_msg = org.feishu.check_user_ready(force=True)
        print(f"Feishu    : {'OK' if fs_ok else 'WARN'} - {fs_msg}")
    else:
        print("Feishu    : Disabled (local-only mode)")
    print(f"Sync Queue: {org.sync_queue.get_stats()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="NoteDrop AI - 桌面 AI 文档投递箱与飞书同步助手")
    parser.add_argument("--once", action="store_true", help="无界面一次性扫描处理 .inbox 后退出")
    parser.add_argument("--sync-existing", action="store_true", help="将本地资料库存量文件补传到飞书")
    parser.add_argument("--undo", action="store_true", help="撤销最近一次归档")
    parser.add_argument("--status", action="store_true", help="快速检查配置、AI 模型与飞书同步队列状态")
    parser.add_argument("--doctor", action="store_true", help="运行完整环境依赖与服务自检（不会提前生成 config.yaml）")
    parser.add_argument("--setup", action="store_true", help="打开图形配置向导修改存放目录、AI 模式与飞书开关")
    args = parser.parse_args()

    if args.doctor:
        run_doctor(load_config(create_if_missing=False))
        return

    if args.status:
        if not CONFIG_PATH.exists():
            print("尚未初始化 config.yaml。请先运行 python app.py（或双击 start_silent.vbs）通过图形向导完成配置。")
            return
        cfg = load_config(create_if_missing=False)
        org = NoteOrganizer(cfg, STATE_DIR, CONFIG_PATH)
        ai_ok, ai_msg = check_ai_ready(cfg)
        fs_ok, fs_msg = org.feishu.check_user_ready() if org.feishu.enabled else (True, "未开启")
        print(f"Inbox: {org.inbox_dir}")
        print(f"Target: {org.target_root}")
        print(f"Indexed hashes: {len(org.hash_index)}")
        print(f"AI ready: {ai_ok} ({ai_msg})")
        print(f"Feishu ready: {fs_ok} ({fs_msg})")
        print(f"Feishu queue: {org.sync_queue.get_stats()}")
        return

    if args.undo:
        org = NoteOrganizer(load_config(create_if_missing=True), STATE_DIR, CONFIG_PATH)
        ok, msg = org.undo_last()
        print(msg)
        return

    if args.once:
        org = NoteOrganizer(load_config(create_if_missing=True), STATE_DIR, CONFIG_PATH)
        recs = org.scan_inbox_headless(async_feishu=False)
        print(f"Processed {len(recs)} file(s).")
        for r in recs:
            print(f"  - {r.original_filename} -> {r.rel_dir}/{r.filename} | {r.doc_type} | {r.reason}")
        return

    if args.sync_existing:
        org = NoteOrganizer(load_config(create_if_missing=True), STATE_DIR, CONFIG_PATH)
        stats = org.sync_existing_library(skip_drafts=True)
        print(f"Sync finished: {stats}")
        return

    lock = SingleInstanceLock("NoteDropAISorterMutex_v1", STATE_DIR)
    if not lock.acquire():
        send_desktop_notification("NoteDrop AI 已在运行", "请查看桌面小组件或右下角托盘图标")
        return

    try:
        run_desktop_qt_app(force_setup=args.setup)
    finally:
        lock.release()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("程序主循环发生未捕获异常")
        raise
