"""持久化异步飞书上传队列：独立后台线程串行同步 + 断网/失败指数退避自动重试。"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from feishu_sync import FeishuSyncer, SyncResult

logger = logging.getLogger("note_sorter")

RETRY_BACKOFF_SECONDS = [30, 60, 180, 300, 600]
MAX_RETRIES = 8


@dataclass
class SyncTask:
    task_id: str
    local_path: str
    rel_dir: str
    md5: str
    filename: str
    created_at: str
    status: str = "pending"  # "pending" | "uploading" | "done" | "failed"
    attempts: int = 0
    next_retry_ts: float = 0.0
    last_error: str = ""
    feishu_mode: str = ""
    feishu_url: str = ""


class AsyncFeishuQueue:
    def __init__(
        self,
        syncer: FeishuSyncer,
        state_dir: Path,
        on_task_finished: Callable[[SyncTask, SyncResult], None] | None = None,
    ):
        self.syncer = syncer
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.queue_file = self.state_dir / "feishu_queue.json"
        self.on_task_finished = on_task_finished

        self._lock = threading.Lock()
        self._wakeup = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.tasks: list[SyncTask] = self._load_tasks()

        # 上次意外退出时残留的 uploading 状态重置为 pending，确保断点续传
        dirty = False
        for t in self.tasks:
            if t.status == "uploading":
                t.status = "pending"
                t.next_retry_ts = 0.0
                dirty = True
        if dirty:
            self._save_tasks()

    def _load_tasks(self) -> list[SyncTask]:
        if not self.queue_file.exists():
            return []
        try:
            raw = json.loads(self.queue_file.read_text(encoding="utf-8"))
            return [SyncTask(**item) for item in raw if isinstance(item, dict)]
        except Exception:
            return []

    def _save_tasks(self) -> None:
        # 仅保留未完成任务 + 最近 100 条已完成/已取消记录，防止文件无限膨胀
        active = [t for t in self.tasks if t.status not in ("done", "cancelled")]
        done = [t for t in self.tasks if t.status == "done"][-100:]
        self.tasks = done + active
        self.queue_file.write_text(
            json.dumps([asdict(t) for t in self.tasks], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="FeishuAsyncQueue", daemon=True)
        self._thread.start()
        logger.info("飞书后台异步同步队列已启动（当前待传 %d 份）", self.get_stats()["pending"])

    def stop(self) -> None:
        self._stop.set()
        self._wakeup.set()
        if self._thread:
            self._thread.join(timeout=3)

    def enqueue(self, local_file: Path, rel_dir: str, file_md5: str) -> SyncTask:
        with self._lock:
            # 同一路径+MD5 已在队列中则不重复入队
            for existing in self.tasks:
                if existing.local_path == str(local_file) and existing.md5 == file_md5 and existing.status in ("pending", "uploading"):
                    return existing
            task = SyncTask(
                task_id=uuid.uuid4().hex[:10],
                local_path=str(local_file),
                rel_dir=rel_dir,
                md5=file_md5,
                filename=local_file.name,
                created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            )
            self.tasks.append(task)
            self._save_tasks()
        self._wakeup.set()
        logger.info("已加入飞书异步同步队列: %s -> %s", local_file.name, rel_dir)
        return task

    def cancel_by_path(self, local_path: str) -> int:
        """文件被用户撤销归档时，同步取消队列中尚未上传的对应任务。"""
        cancelled = 0
        target = str(Path(local_path)).lower()
        with self._lock:
            for t in self.tasks:
                if str(Path(t.local_path)).lower() == target and t.status in ("pending", "failed"):
                    t.status = "cancelled"
                    t.last_error = "用户已撤销归档"
                    cancelled += 1
            if cancelled:
                self._save_tasks()
        return cancelled

    def retry_all_failed_now(self) -> int:
        """立刻将所有失败/待重试任务重置为立即同步。"""
        count = 0
        with self._lock:
            for t in self.tasks:
                if t.status in ("failed", "pending") and (t.attempts > 0 or t.status == "failed"):
                    t.status = "pending"
                    t.next_retry_ts = 0.0
                    if t.attempts >= MAX_RETRIES:
                        t.attempts = 0
                    count += 1
            if count:
                self._save_tasks()
        if count:
            self._wakeup.set()
        return count

    def get_stats(self) -> dict[str, int]:
        with self._lock:
            pending = sum(1 for t in self.tasks if t.status == "pending")
            uploading = sum(1 for t in self.tasks if t.status == "uploading")
            failed = sum(1 for t in self.tasks if t.status == "failed")
            done = sum(1 for t in self.tasks if t.status == "done")
            retrying = sum(1 for t in self.tasks if t.status == "pending" and t.attempts > 0)
        return {
            "pending": pending,
            "uploading": uploading,
            "retrying": retrying,
            "failed": failed,
            "done": done,
        }

    def _pick_next_task(self) -> tuple[SyncTask | None, float]:
        now = time.time()
        nearest_wait = 10.0
        with self._lock:
            for t in self.tasks:
                if t.status != "pending":
                    continue
                if t.next_retry_ts <= now:
                    t.status = "uploading"
                    self._save_tasks()
                    return t, 0.0
                wait_sec = max(0.5, t.next_retry_ts - now)
                if wait_sec < nearest_wait:
                    nearest_wait = wait_sec
        return None, nearest_wait

    def _loop(self) -> None:
        while not self._stop.is_set():
            task, wait_sec = self._pick_next_task()
            if task is None:
                self._wakeup.wait(timeout=wait_sec)
                self._wakeup.clear()
                continue

            local_path = Path(task.local_path)
            if not local_path.exists():
                with self._lock:
                    task.status = "cancelled"
                    task.last_error = "本地文件已不存在（可能已被撤销或移走）"
                    self._save_tasks()
                continue

            try:
                res = self.syncer.sync_file(local_path, task.rel_dir, task.md5)
            except Exception as exc:
                res = SyncResult(ok=False, mode="error", message=str(exc))

            with self._lock:
                if res.ok:
                    task.status = "done"
                    task.feishu_mode = res.mode
                    task.feishu_url = res.url
                    task.last_error = ""
                    logger.info("飞书后台同步完成: %s (%s)", task.filename, res.message)
                else:
                    task.attempts += 1
                    task.last_error = res.message
                    if task.attempts >= MAX_RETRIES:
                        task.status = "failed"
                        logger.warning("飞书同步多次失败已暂停重试 (%s): %s", task.filename, res.message)
                    else:
                        backoff = RETRY_BACKOFF_SECONDS[min(task.attempts - 1, len(RETRY_BACKOFF_SECONDS) - 1)]
                        task.status = "pending"
                        task.next_retry_ts = time.time() + backoff
                        logger.warning(
                            "飞书同步失败，%ds 后自动第 %d 次重试 (%s): %s",
                            backoff,
                            task.attempts,
                            task.filename,
                            res.message,
                        )
                self._save_tasks()

            if self.on_task_finished:
                try:
                    self.on_task_finished(task, res)
                except Exception:
                    logger.exception("飞书同步回调处理异常")
