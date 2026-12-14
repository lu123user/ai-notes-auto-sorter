"""飞书云空间联动模块：基于 lark-cli 实现目录映射、Word/MD 自动转在线文档、PDF/PPT 原文件上传。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from platform_utils import subprocess_no_window_flags


CONFLICT_CODES = ("232140101", "232140100", "233523001")


@dataclass
class SyncResult:
    ok: bool
    mode: str  # "docx_import" | "raw_upload" | "skipped" | "disabled" | "error"
    token: str = ""
    url: str = ""
    message: str = ""


class FeishuSyncer:
    def __init__(self, config: dict[str, Any], state_dir: Path):
        self.cfg = config.get("feishu", {})
        self.enabled = bool(self.cfg.get("enabled", False))
        self.root_folder_name = str(self.cfg.get("root_folder_name", "NoteDrop资料库"))
        self.convert_exts = {e.lower() for e in self.cfg.get("convert_to_docx", [".docx", ".doc", ".md", ".txt"])}
        self.raw_exts = {
            e.lower()
            for e in self.cfg.get("upload_raw", [".pdf", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".webp"])
        }

        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.folder_cache_file = self.state_dir / "feishu_folders.json"
        self.synced_files_file = self.state_dir / "feishu_synced.json"
        self.folder_cache: dict[str, str] = self._load_json(self.folder_cache_file, {})
        self.synced_files: dict[str, dict[str, Any]] = self._load_json(self.synced_files_file, {})

        # 串行锁：确保对飞书云空间的建目录和 import 操作严格串行，避免服务端并发冲突
        self._lock = threading.Lock()
        self._cli_path = self._find_cli()
        self._auth_cache: tuple[float, bool, str] = (0.0, False, "")

    @staticmethod
    def _find_cli() -> str:
        for candidate in ("lark-cli.cmd", "lark-cli.exe", "lark-cli"):
            found = shutil.which(candidate)
            if found:
                return found
        extra_paths = [
            Path(os.environ.get("APPDATA", "")) / "npm" / "lark-cli.cmd",
            Path.home() / ".npm-global" / "bin" / "lark-cli",
            Path("/opt/homebrew/bin/lark-cli"),
            Path("/usr/local/bin/lark-cli"),
        ]
        for cand_path in extra_paths:
            if cand_path.exists():
                return str(cand_path)
        return "lark-cli"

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

    def _run_cli(self, args: list[str], cwd: Path | None = None, timeout: int = 180) -> tuple[bool, dict[str, Any], str]:
        env = os.environ.copy()
        env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
        env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"

        cmd = [self._cli_path] + args
        creationflags = subprocess_no_window_flags()

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd) if cwd else None,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creationflags,
            )
        except Exception as exc:
            return False, {}, f"调用 lark-cli 异常: {exc}"

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        parsed: dict[str, Any] = {}
        if stdout:
            try:
                parsed = json.loads(stdout)
            except Exception:
                # 尝试提取最后一段 JSON 对象
                idx = stdout.find("{")
                if idx != -1:
                    try:
                        parsed = json.loads(stdout[idx:])
                    except Exception:
                        parsed = {}

        if proc.returncode == 0 and parsed.get("ok") is True:
            return True, parsed, ""

        err_msg = ""
        if stderr:
            try:
                err_obj = json.loads(stderr)
                err_info = err_obj.get("error", {})
                err_msg = err_info.get("message") or stderr
                if err_info.get("hint"):
                    err_msg = f"{err_msg} ({err_info['hint']})"
            except Exception:
                err_msg = stderr
        elif parsed:
            err_msg = str(parsed.get("error", parsed))
        else:
            err_msg = f"退出码 {proc.returncode}"
        return False, parsed, err_msg

    def check_user_ready(self, force: bool = False) -> tuple[bool, str]:
        now = time.time()
        if not force and self._auth_cache[1] and (now - self._auth_cache[0] < 60.0):
            return self._auth_cache[1], self._auth_cache[2]
        try:
            env = os.environ.copy()
            env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
            env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
            creationflags = subprocess_no_window_flags()
            proc = subprocess.run(
                [self._cli_path, "auth", "status", "--json"],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                creationflags=creationflags,
            )
            info = json.loads((proc.stdout or "{}").strip())
            user_info = info.get("identities", {}).get("user", {})
            if user_info.get("available"):
                msg = f"已登录用户: {user_info.get('userName', 'user')}"
                self._auth_cache = (now, True, msg)
                return True, msg
            msg = user_info.get("message") or "飞书用户未登录，请运行 lark-cli auth login --domain drive"
            self._auth_cache = (now, False, msg)
            return False, msg
        except Exception as exc:
            return False, f"检查飞书登录态失败: {exc}"

    def _list_folder_children(self, folder_token: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page_token = ""
        while True:
            params: dict[str, Any] = {"folder_token": folder_token, "page_size": 200}
            if page_token:
                params["page_token"] = page_token
            ok, payload, _ = self._run_cli(
                [
                    "drive",
                    "files",
                    "list",
                    "--as",
                    "user",
                    "--params",
                    json.dumps(params, ensure_ascii=False),
                    "--format",
                    "json",
                ]
            )
            if not ok:
                break
            data = payload.get("data", {})
            files = data.get("files") or []
            results.extend(files)
            if not data.get("has_more"):
                break
            page_token = data.get("next_page_token") or ""
            if not page_token:
                break
        return results

    def _ensure_single_folder(self, parent_token: str, name: str, cache_key: str) -> str:
        if cache_key in self.folder_cache:
            return self.folder_cache[cache_key]

        # 先查询父目录下是否已有同名文件夹，避免重复创建
        children = self._list_folder_children(parent_token)
        for item in children:
            if item.get("type") == "folder" and item.get("name") == name and item.get("token"):
                token = str(item["token"])
                self.folder_cache[cache_key] = token
                self._save_json(self.folder_cache_file, self.folder_cache)
                return token

        # 不存在则创建
        args = ["drive", "+create-folder", "--as", "user", "--name", name, "--format", "json"]
        if parent_token:
            args.extend(["--folder-token", parent_token])
        ok, payload, err = self._run_cli(args)
        if not ok:
            raise RuntimeError(f"创建飞书文件夹 [{name}] 失败: {err}")

        data = payload.get("data", {})
        token = str(data.get("folder_token") or data.get("token") or "")
        if not token:
            raise RuntimeError(f"创建飞书文件夹 [{name}] 未返回 folder_token: {payload}")

        self.folder_cache[cache_key] = token
        self._save_json(self.folder_cache_file, self.folder_cache)
        return token

    def ensure_remote_path(self, rel_dir: str) -> str:
        """确保飞书云空间存在 根目录/学习笔记/<rel_dir>，返回最末级 folder_token。"""
        root_token = self._ensure_single_folder("", self.root_folder_name, "__root__")
        parts = [p.strip() for p in rel_dir.replace("\\", "/").split("/") if p.strip()]
        current_token = root_token
        acc_path = ""
        for part in parts:
            acc_path = f"{acc_path}/{part}" if acc_path else part
            current_token = self._ensure_single_folder(current_token, part, acc_path)
        return current_token

    def sync_file(self, local_file: Path, rel_dir: str, file_md5: str) -> SyncResult:
        if not self.enabled:
            return SyncResult(ok=True, mode="disabled", message="飞书联动已关闭")

        with self._lock:
            sync_key = f"{rel_dir}/{local_file.name}"
            prev = self.synced_files.get(sync_key)
            if prev and prev.get("md5") == file_md5:
                return SyncResult(
                    ok=True,
                    mode="skipped",
                    token=prev.get("token", ""),
                    url=prev.get("url", ""),
                    message="飞书已存在相同版本，跳过重复同步",
                )

            ready, ready_msg = self.check_user_ready()
            if not ready:
                return SyncResult(ok=False, mode="error", message=ready_msg)

            try:
                folder_token = self.ensure_remote_path(rel_dir)
            except Exception as exc:
                return SyncResult(ok=False, mode="error", message=str(exc))

            ext = local_file.suffix.lower()
            if ext in self.convert_exts:
                res = self._import_as_docx(local_file, folder_token)
            elif ext in self.raw_exts:
                res = self._upload_raw_file(local_file, folder_token)
            else:
                res = self._upload_raw_file(local_file, folder_token)

            if res.ok:
                self.synced_files[sync_key] = {
                    "md5": file_md5,
                    "mode": res.mode,
                    "token": res.token,
                    "url": res.url,
                    "synced_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                self._save_json(self.synced_files_file, self.synced_files)
            return res

    def _import_as_docx(self, local_file: Path, folder_token: str) -> SyncResult:
        """将 Word/MD/TXT 导入为飞书在线文档（自动串行重试并发冲突）。"""
        rel_file = f"./{local_file.name}"
        doc_title = local_file.stem
        args = [
            "drive",
            "+import",
            "--as",
            "user",
            "--file",
            rel_file,
            "--type",
            "docx",
            "--folder-token",
            folder_token,
            "--name",
            doc_title,
            "--format",
            "json",
        ]

        last_err = ""
        for attempt in range(3):
            ok, payload, err = self._run_cli(args, cwd=local_file.parent, timeout=240)
            if ok:
                data = payload.get("data", {})
                # 处理异步超时情况：继续轮询一次 task_result
                if data.get("timed_out") and data.get("ticket"):
                    ticket = str(data["ticket"])
                    for _ in range(6):
                        time.sleep(3)
                        t_ok, t_payload, _ = self._run_cli(
                            [
                                "drive",
                                "+task_result",
                                "--as",
                                "user",
                                "--scenario",
                                "import",
                                "--ticket",
                                ticket,
                                "--format",
                                "json",
                            ]
                        )
                        if t_ok and t_payload.get("data", {}).get("ready"):
                            data = t_payload.get("data", {})
                            break

                token = str(data.get("token") or data.get("file_token") or "")
                url = str(data.get("url") or "")
                return SyncResult(
                    ok=True,
                    mode="docx_import",
                    token=token,
                    url=url,
                    message="已转为飞书在线文档",
                )

            last_err = err
            if any(code in err for code in CONFLICT_CODES) or "rate" in err.lower():
                time.sleep(3 * (attempt + 1))
                continue
            break

        return SyncResult(ok=False, mode="error", message=f"导入在线文档失败: {last_err}")

    def _upload_raw_file(self, local_file: Path, folder_token: str) -> SyncResult:
        """将 PDF/PPT 等原文件上传到飞书对应文件夹（若云端同名已存在则先检测或覆盖）。"""
        rel_file = f"./{local_file.name}"
        args = [
            "drive",
            "+upload",
            "--as",
            "user",
            "--file",
            rel_file,
            "--folder-token",
            folder_token,
            "--format",
            "json",
        ]
        ok, payload, err = self._run_cli(args, cwd=local_file.parent, timeout=240)
        if not ok:
            return SyncResult(ok=False, mode="error", message=f"上传文件失败: {err}")

        data = payload.get("data", {})
        token = str(data.get("file_token") or data.get("token") or "")
        url = str(data.get("url") or "")
        return SyncResult(
            ok=True,
            mode="raw_upload",
            token=token,
            url=url,
            message="已上传到飞书云空间",
        )
