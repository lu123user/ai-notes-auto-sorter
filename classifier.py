"""通用多模态语义分类引擎：支持本地 Ollama、云端 OpenAI 兼容 API（如 DeepSeek/百炼/SiliconFlow）与纯本地规则兜底。"""
from __future__ import annotations

import gc
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import requests

from extractor import extract_images_b64, extract_text, is_image_file
from models import ClassifyResult
from platform_utils import expand_path

logger = logging.getLogger("note_sorter")

INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
STANDARD_SUBDIRS = [
    "01-笔记与总结",
    "02-文档与资料",
    "03-实践与报告",
    "99-历史草稿",
]
KNOWN_EXTS = (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".md", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".bmp")


def sanitize_filename(name: str, fallback_ext: str) -> str:
    cleaned = INVALID_WIN_CHARS.sub("_", (name or "").strip()).strip(". ")
    if not cleaned:
        return f"未命名文档{fallback_ext}"
    if fallback_ext and not cleaned.lower().endswith(fallback_ext.lower()):
        p = Path(cleaned)
        if p.suffix.lower() in KNOWN_EXTS:
            cleaned = p.stem + fallback_ext
        else:
            cleaned = cleaned + fallback_ext
    p = Path(cleaned)
    if len(p.stem) > 72:
        cleaned = p.stem[:72].rstrip(" _-") + p.suffix
    return cleaned


def sanitize_folder_name(name: str) -> str:
    cleaned = INVALID_WIN_CHARS.sub("-", (name or "").strip()).strip(". ")
    return cleaned[:48]


class NoteClassifier:
    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.target_root = expand_path(config.get("target_root", "~/NoteDrop"))
        self.courses: list[dict[str, Any]] = config.get("courses", [])
        self.subdir_rules: dict[str, dict[str, Any]] = config.get("subdir_rules", {})
        self.ai_cfg: dict[str, Any] = config.get("ai", {})
        self.ui_cfg: dict[str, Any] = config.get("ui", {})
        self.profile_cfg: dict[str, Any] = config.get("profile", {})

    def list_existing_courses(self) -> dict[str, list[str]]:
        """合并本地笔记库实际存在的课程文件夹与 config.yaml 课程定义。"""
        catalog: dict[str, list[str]] = {}
        for c in self.courses:
            folder = c["folder"]
            subs = [s for s in dict.fromkeys(c.get("subdirs", {}).values()) if s]
            catalog[folder] = subs

        if self.target_root.exists():
            for d in sorted(self.target_root.iterdir(), key=lambda x: x.name):
                if not d.is_dir():
                    continue
                if d.name in ("00-待确认", "_重复跳过") or d.name.startswith("."):
                    continue
                disk_subs = [
                    sd.name
                    for sd in sorted(d.iterdir(), key=lambda x: x.name)
                    if sd.is_dir() and not sd.name.startswith(".")
                ]
                if d.name in catalog:
                    catalog[d.name] = list(dict.fromkeys(catalog[d.name] + disk_subs))
                else:
                    catalog[d.name] = disk_subs
        return catalog

    @staticmethod
    def _next_course_prefix(existing_courses: list[str]) -> str:
        max_num = 0
        for name in existing_courses:
            m = re.match(r"^(\d{2})-", name)
            if m:
                n = int(m.group(1))
                if n < 90:
                    max_num = max(max_num, n)
        return f"{max_num + 1:02d}"

    def classify(self, file_path: Path) -> ClassifyResult:
        body_text = extract_text(file_path)
        min_chars = int(self.ai_cfg.get("scanned_pdf_min_chars", 80))

        images_b64: list[str] = []
        effective_chars = len(re.sub(r"\s+", "", body_text))
        if is_image_file(file_path):
            images_b64 = extract_images_b64(file_path, max_pages=1)
        elif file_path.suffix.lower() == ".pdf" and effective_chars < min_chars:
            logger.info("检测到扫描版/少文字 PDF（仅 %d 字），启用视觉识图: %s", effective_chars, file_path.name)
            images_b64 = extract_images_b64(file_path, max_pages=2)

        try:
            provider = str(self.ai_cfg.get("provider", "ollama")).lower()
            if self.ai_cfg.get("enabled", True) and provider != "rules_only":
                if provider == "ollama":
                    ai_res = self._classify_with_ollama(file_path, body_text, images_b64=images_b64)
                    if ai_res is not None:
                        return ai_res
                elif provider == "openai_compatible":
                    ai_res = self._classify_with_openai_compatible(file_path, body_text, images_b64=images_b64)
                    if ai_res is not None:
                        return ai_res

            return self._classify_fallback(file_path, body_text)
        finally:
            if images_b64:
                images_b64.clear()
                gc.collect()

    def _build_prompts(
        self,
        file_path: Path,
        body_text: str,
        use_vision: bool,
    ) -> tuple[str, str, dict[str, list[str]], dict[str, Any]]:
        catalog = self.list_existing_courses()
        desc_map = {c["folder"]: c.get("description", "") for c in self.courses}
        next_prefix = self._next_course_prefix(list(catalog.keys()))
        allow_new = bool(self.ai_cfg.get("allow_new_course", True))
        user_role = str(self.profile_cfg.get("user_role", "大学生 / 自学者 / 科研人员")).strip()
        ext = file_path.suffix.lower()

        course_lines = []
        for folder, subs in catalog.items():
            desc = desc_map.get(folder, "")
            sub_str = " / ".join(subs) if subs else "(无子目录，直接放在课程目录下)"
            desc_part = f" —— 涵盖: {desc}" if desc else ""
            course_lines.append(f"- {folder}{desc_part}\n  已有子目录: {sub_str}")
        courses_text = "\n".join(course_lines) if course_lines else "(暂无已有课程目录，请按学科建议新建规范目录)"

        system_prompt = (
            f"你是一个精准的学习资料归档助手（服务对象：{user_role}）。\n"
            "请仔细阅读文件名和文档内容片段，输出严格符合 Schema 的 JSON。\n\n"
            "【核心分类原则（务必严格遵守）】\n"
            "1. 严格区分「考前冲刺与笔记」与「作业/实验报告/汇报」：\n"
            "   - 只要文档是个人提交的作业、实验报告、仿真实验、课程论文、调研报告、PPT汇报、或封面有学号/姓名/实验目的/实验结果，**绝对不能**放进「01-考前冲刺与笔记」，必须放入该课程的作业/实验/汇报子目录！\n"
            "   - 只有知识点总结、复习笔记、考前冲刺手册、必考题解析、课堂笔记，才放进「01-考前冲刺与笔记」。\n"
            "   - 老师发的讲义、章节PPT、教学课件，放进「02-课件」。\n"
            "   - 纯学术论文/英文参考资料，放进参考文献子目录。\n"
            "2. 课程匹配、新课程识别与「00-待确认」边界（极其重要，严禁强行凑数！）：\n"
            "   - 只有当文档内容与【已有课程目录】中某门课的涵盖范围**真正相关**时，才选该已有课程（is_new_course=false）。\n"
            f"   - 如果文档明确属于一门全新的、与已有课程无关的独立学科/课程（如量子力学、高等数学、线性代数、大学物理、机器学习、数据结构等），且 allow_new_course={str(allow_new).lower()}，**必须**设 is_new_course=true，按编号格式「{next_prefix}-课程名」给出建议新课程名（例如「{next_prefix}-量子力学」），子目录从 01-考前冲刺与笔记 / 02-课件 / 03-作业与实验 中选！**绝对禁止**把无关学科硬塞进不相关的老课程！\n"
            "   - 如果文档只是无意义乱码、简短测试文本（如 hello world）、或信息严重不足无法判断属于任何课程，**必须**返回 course=\"00-待确认\"、is_new_course=false、subdir=\"\"、confidence<=0.3！绝不要胡乱给高置信度！\n"
            f"   - 参考反例1：文件「新建文本文档.md」写着量子力学薛定谔方程 → course=\"{next_prefix}-量子力学\", is_new_course=true, subdir=\"01-考前冲刺与笔记\", confidence=0.95。\n"
            "   - 参考反例2：文件「asdf1234.txt」写着 hello world 12345 → course=\"00-待确认\", is_new_course=false, subdir=\"\", confidence=0.2。\n"
            "3. 自动补充清晰标题（suggested_filename）：\n"
            f"   - 必须保留原文件后缀「{ext}」。\n"
            "   - 如果原文件名模糊或无主题（如 新建文档.docx、未命名.pdf、扫描件1.pdf、微信图片.png 等），根据内容提炼简洁清晰的中文标题（25字以内）。\n"
            "   - 如果原文件名已经清晰表达主题和类型，请直接保留原文件名！\n"
            "4. reason 用一句简短中文（25字以内）说明判断依据。"
        )

        if use_vision:
            user_prompt = (
                f"【已有课程目录】\n{courses_text}\n\n"
                f"【待分类文件（图片笔记 / 扫描版 PDF 识图）】\n"
                f"原文件名: {file_path.name}\n"
                f"文件后缀: {ext}\n"
                f"请直接仔细阅读附带图片中的文字、标题、公式、图表或结构，判断它属于哪门课程和什么类型，"
                f"如果原文件名模糊（如屏幕截图、微信图片、扫描件等），务必根据图片内容起一个考前一看就懂的清晰中文文件名（保留后缀 {ext}）。"
            )
        else:
            user_prompt = (
                f"【已有课程目录】\n{courses_text}\n\n"
                f"【待分类文件】\n"
                f"原文件名: {file_path.name}\n"
                f"文件后缀: {ext}\n"
                f"正文与封面提取（前 2500 字）:\n"
                f"{body_text[:2500] if body_text.strip() else '(未能提取到正文文字，请仅依据文件名谨慎判断，若无法确定请给低置信度 confidence<=0.3)'}"
            )

        schema = {
            "type": "object",
            "properties": {
                "course": {"type": "string"},
                "is_new_course": {"type": "boolean"},
                "subdir": {"type": "string"},
                "doc_type": {
                    "type": "string",
                    "enum": ["考前冲刺笔记", "课件讲义", "作业与实验报告", "参考文献", "历史草稿", "其他"],
                },
                "suggested_filename": {"type": "string"},
                "confidence": {"type": "number"},
                "reason": {"type": "string"},
            },
            "required": [
                "course",
                "is_new_course",
                "subdir",
                "doc_type",
                "suggested_filename",
                "confidence",
                "reason",
            ],
        }
        return system_prompt, user_prompt, catalog, schema

    def _postprocess_ai_json(
        self,
        data: dict[str, Any],
        file_path: Path,
        catalog: dict[str, list[str]],
        tag: str,
    ) -> ClassifyResult:
        ext = file_path.suffix.lower()
        auto_rename = bool(self.ui_cfg.get("auto_rename", True))

        course = sanitize_folder_name(str(data.get("course", "")))
        subdir = sanitize_folder_name(str(data.get("subdir", "")))
        is_new_course = bool(data.get("is_new_course", False))
        doc_type = str(data.get("doc_type", "其他"))
        confidence = float(data.get("confidence", 0.5))
        reason = str(data.get("reason", "AI语义识别")).strip()

        if not course:
            course = "00-待确认"
            subdir = ""
            is_new_course = False
            confidence = 0.0

        # 课程名归一化（防止轻量模型漏写 "01-" 前缀把已有课程误判为新课）
        if course and course not in catalog and course != "00-待确认":
            stripped = re.sub(r"^\d{2}-", "", course).strip()
            for existing in catalog:
                ex_stripped = re.sub(r"^\d{2}-", "", existing).strip()
                if stripped == ex_stripped or (len(stripped) >= 4 and (stripped in ex_stripped or ex_stripped in stripped)):
                    course = existing
                    is_new_course = False
                    break

        if course in catalog:
            is_new_course = False
        elif course != "00-待确认":
            is_new_course = True

        if course in catalog and len(catalog[course]) == 0:
            subdir = ""

        # 硬性防线：对齐文档角色与子目录，防止作业/报告混入纯笔记目录
        if course in catalog and catalog[course]:
            subs = catalog[course]
            is_note_dir = any(k in subdir for k in ("考前冲刺", "笔记", "总结", "纪要"))
            is_work_dir = any(k in subdir for k in ("作业", "实验", "汇报", "报告", "实践", "方案"))
            if doc_type == "作业与实验报告" and is_note_dir:
                subdir = next((s for s in subs if any(k in s for k in ("作业", "实验", "汇报", "报告", "实践", "方案"))), subs[0])
            elif doc_type == "考前冲刺笔记" and is_work_dir:
                note_sub = next((s for s in subs if any(k in s for k in ("考前", "笔记", "冲刺", "总结", "纪要"))), "")
                if note_sub:
                    subdir = note_sub

        suggested_fn = (
            sanitize_filename(str(data.get("suggested_filename", file_path.name)), ext)
            if auto_rename
            else file_path.name
        )
        rel_dir = f"{course}/{subdir}" if subdir else course
        is_uncertain = confidence < 0.65 or course == "00-待确认"

        return ClassifyResult(
            course=course,
            subdir=subdir,
            rel_dir=rel_dir,
            doc_type=doc_type,
            suggested_filename=suggested_fn,
            confidence=round(confidence, 2),
            reason=f"{tag}: {reason}",
            is_new_course=is_new_course,
            is_uncertain=is_uncertain,
            used_ai=True,
        )

    def _classify_with_ollama(
        self,
        file_path: Path,
        body_text: str,
        images_b64: list[str] | None = None,
    ) -> ClassifyResult | None:
        base_url = str(self.ai_cfg.get("ollama_url", "http://127.0.0.1:11434")).rstrip("/")
        use_vision = bool(images_b64)
        vision_model = str(self.ai_cfg.get("vision_model", "")).strip()
        if use_vision and not vision_model:
            use_vision = False
        model = vision_model if use_vision else str(self.ai_cfg.get("model", "qwen2.5:7b"))
        keep_alive = str(self.ai_cfg.get("keep_alive", "2m"))
        timeout = int(self.ai_cfg.get("timeout_seconds", 90))

        system_prompt, user_prompt, catalog, schema = self._build_prompts(file_path, body_text, use_vision)
        user_msg: dict[str, Any] = {"role": "user", "content": user_prompt}
        if use_vision and images_b64:
            user_msg["images"] = images_b64

        try:
            resp = requests.post(
                f"{base_url}/api/chat",
                proxies={"http": None, "https": None},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        user_msg,
                    ],
                    "format": schema,
                    "stream": False,
                    "keep_alive": keep_alive,
                    "options": {
                        "temperature": 0.1,
                        "num_ctx": 4096,
                    },
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            raw_content = resp.json().get("message", {}).get("content", "").strip()
            data = json.loads(raw_content)
        except Exception as exc:
            logger.warning("Ollama 分类调用失败，降级到本地规则: %s", exc)
            return None

        return self._postprocess_ai_json(data, file_path, catalog, "AI视觉" if use_vision else "AI")

    def _classify_with_openai_compatible(
        self,
        file_path: Path,
        body_text: str,
        images_b64: list[str] | None = None,
    ) -> ClassifyResult | None:
        """支持任意 OpenAI 兼容 API（DeepSeek / 阿里百炼 / SiliconFlow / Groq / OpenAI），无独立显卡电脑也能畅用。"""
        base_url = str(self.ai_cfg.get("api_base_url", "https://api.deepseek.com/v1")).rstrip("/")
        api_key_env = str(self.ai_cfg.get("api_key_env", "OPENAI_API_KEY"))
        api_key = os.environ.get(api_key_env, "").strip() or str(self.ai_cfg.get("api_key", "")).strip()
        if not api_key:
            logger.warning("未检测到 API Key（环境变量 %s），降级到本地规则", api_key_env)
            return None

        use_vision = bool(images_b64 and self.ai_cfg.get("vision_model"))
        model = str(self.ai_cfg.get("vision_model")) if use_vision else str(self.ai_cfg.get("model", "deepseek-chat"))
        timeout = int(self.ai_cfg.get("timeout_seconds", 60))

        system_prompt, user_prompt, catalog, _schema = self._build_prompts(file_path, body_text, use_vision)
        system_prompt += (
            '\n\n请只返回一个纯 JSON 对象（不要加 ```json 代码块），必须包含字段：'
            '{"course": "...", "is_new_course": false, "subdir": "...", '
            '"doc_type": "考前冲刺笔记|课件讲义|作业与实验报告|参考文献|历史草稿|其他", '
            '"suggested_filename": "...", "confidence": 0.9, "reason": "..."}'
        )

        if use_vision and images_b64:
            user_content: Any = [{"type": "text", "text": user_prompt}]
            for b64 in images_b64:
                user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        else:
            user_content = user_prompt

        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                    "temperature": 0.1,
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            raw_content = resp.json()["choices"][0]["message"]["content"].strip()
            s = raw_content.find("{")
            e = raw_content.rfind("}")
            if s == -1 or e == -1:
                return None
            data = json.loads(raw_content[s : e + 1])
        except Exception as exc:
            logger.warning("OpenAI 兼容 API 调用失败，降级到本地规则: %s", exc)
            return None

        return self._postprocess_ai_json(data, file_path, catalog, "云端AI视觉" if use_vision else "云端AI")

    def _classify_fallback(self, file_path: Path, body_text: str) -> ClassifyResult:
        """纯本地关键词规则兜底（0 显存、0 API）。"""
        name_lower = file_path.name.lower()
        body_lower = body_text.lower()

        best_course: dict[str, Any] | None = None
        best_score = 0
        best_hits: list[str] = []

        for course in self.courses:
            fn_score, fn_hits = self._score_text(name_lower, course.get("filename_keywords", []), weight=4)
            ct_score, ct_hits = self._score_text(
                body_lower,
                course.get("filename_keywords", []) + course.get("content_keywords", []),
                weight=2,
            )
            total = fn_score + ct_score
            if total > best_score:
                best_score = total
                best_course = course
                best_hits = fn_hits + [f"正文:{h}" for h in ct_hits[:3]]

        threshold = int(self.config.get("confidence_threshold", 3))
        if best_course is None or best_score < threshold:
            return ClassifyResult(
                course="00-待确认",
                subdir="",
                rel_dir="00-待确认",
                doc_type="其他",
                suggested_filename=file_path.name,
                confidence=0.2,
                reason="本地规则未命中，请手动确认",
                is_new_course=False,
                is_uncertain=True,
                used_ai=False,
            )

        subdirs = best_course.get("subdirs", {})
        bucket = "default"
        doc_type = "其他"
        for b_key, d_label in (
            ("drafts", "历史草稿"),
            ("homework", "作业与实验报告"),
            ("exam_notes", "考前冲刺笔记"),
            ("slides", "课件讲义"),
        ):
            kws = self.subdir_rules.get(b_key, {}).get("keywords", [])
            if any(k.lower() in name_lower or k.lower() in body_lower[:800] for k in kws):
                bucket = b_key
                doc_type = d_label
                break

        subdir = subdirs.get(bucket, subdirs.get("default", ""))
        course_folder = best_course["folder"]
        rel_dir = f"{course_folder}/{subdir}" if subdir else course_folder
        return ClassifyResult(
            course=course_folder,
            subdir=subdir,
            rel_dir=rel_dir,
            doc_type=doc_type,
            suggested_filename=file_path.name,
            confidence=0.6,
            reason=f"本地规则 [{'、'.join(best_hits[:3])}]",
            is_new_course=False,
            is_uncertain=True,
            used_ai=False,
        )

    @staticmethod
    def _score_text(text_lower: str, keywords: list[str], weight: int) -> tuple[int, list[str]]:
        if not text_lower:
            return 0, []
        score = 0
        hits: list[str] = []
        seen: set[str] = set()
        for kw in keywords:
            k = kw.strip().lower()
            if not k or k in seen:
                continue
            seen.add(k)
            if k in text_lower:
                score += weight
                hits.append(kw)
        return score, hits
