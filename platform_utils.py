"""跨平台系统工具：路径展开、文件管理器打开、原生桌面通知、单实例锁与无黑框子进程标志。"""
from __future__ import annotations

import logging
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger("note_sorter")


def expand_path(raw: str | Path) -> Path:
    """展开 ~ 与环境变量，兼容 Windows / macOS / Linux。"""
    return Path(os.path.expandvars(os.path.expanduser(str(raw)))).resolve()


def subprocess_no_window_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def open_in_file_manager(path: Path | str) -> None:
    p = Path(path)
    try:
        if os.name == "nt":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception as exc:
        logger.debug("打开路径失败 %s: %s", p, exc)


def send_desktop_notification(
    title: str,
    msg: str,
    folder_to_open: str = "",
    url_to_open: str = "",
    app_name: str = "NoteDrop AI",
) -> None:
    """跨平台轻量桌面通知（失败时静默降级，永不崩溃）。"""
    short_msg = (msg or "")[:240]
    try:
        if os.name == "nt":
            from winotify import Notification

            toast = Notification(
                app_id=app_name,
                title=title,
                msg=short_msg,
                duration="short",
            )
            if url_to_open:
                toast.add_actions(label="在飞书中打开", launch=url_to_open)
            if folder_to_open:
                toast.add_actions(label="打开本地目录", launch=folder_to_open)
            toast.show()
        elif sys.platform == "darwin":
            safe_title = title.replace('"', '\\"')
            safe_msg = short_msg.replace('"', '\\"').replace("\n", " ")
            subprocess.Popen(
                ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            subprocess.Popen(
                ["notify-send", title, short_msg],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception as exc:
        logger.debug("发送桌面通知失败: %s", exc)


class SingleInstanceLock:
    """跨平台单实例锁：Windows 使用内核命名 Mutex，macOS/Linux 使用 fcntl 文件锁。"""

    def __init__(self, lock_name: str, lock_dir: Path):
        self.lock_name = lock_name
        self.lock_dir = lock_dir
        self._handle: Any = None
        self._file: Any = None

    def acquire(self) -> bool:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            mutex = kernel32.CreateMutexW(None, False, f"Local\\{self.lock_name}")
            last_err = ctypes.get_last_error()
            if not mutex:
                return False
            if last_err == 183:  # ERROR_ALREADY_EXISTS
                kernel32.CloseHandle(mutex)
                return False
            self._handle = mutex
            return True

        # POSIX
        try:
            import fcntl

            self.lock_dir.mkdir(parents=True, exist_ok=True)
            lock_file = self.lock_dir / f"{self.lock_name}.lock"
            f = lock_file.open("w", encoding="utf-8")
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            f.write(str(os.getpid()))
            f.flush()
            self._file = f
            return True
        except Exception:
            return False

    def release(self) -> None:
        if os.name == "nt" and self._handle:
            try:
                import ctypes
                from ctypes import wintypes

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None
        if self._file:
            try:
                self._file.close()
            except Exception:
                pass
            self._file = None


def get_system_summary() -> dict[str, str]:
    return {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "arch": platform.machine(),
    }
