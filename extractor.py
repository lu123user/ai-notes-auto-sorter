"""轻量多格式内容提取器（全部重型库延迟导入，启动零内存开销）。"""
from __future__ import annotations

import base64
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

MAX_CHARS = 3000
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def is_image_file(file_path: Path) -> bool:
    return file_path.suffix.lower() in IMAGE_EXTS


def extract_text(file_path: Path, max_chars: int = MAX_CHARS) -> str:
    ext = file_path.suffix.lower()
    if ext in IMAGE_EXTS:
        return ""
    try:
        if ext == ".pdf":
            return _extract_pdf(file_path, max_chars)
        if ext == ".docx":
            return _extract_docx(file_path, max_chars)
        if ext == ".pptx":
            return _extract_pptx(file_path, max_chars)
        if ext in (".md", ".txt"):
            return _extract_plain(file_path, max_chars)
    except Exception:
        return ""
    return ""


def _pil_to_jpeg_b64(img: object, max_side: int = 1280, quality: int = 85) -> str:
    from PIL import Image

    im: Image.Image = img  # type: ignore[assignment]
    if im.mode != "RGB":
        im = im.convert("RGB")
    w, h = im.size
    longest = max(w, h)
    if longest > max_side:
        scale = max_side / float(longest)
        im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def extract_images_b64(file_path: Path, max_pages: int = 2, max_side: int = 1280) -> list[str]:
    """将图片笔记或扫描版 PDF 前几页转为紧凑 JPEG base64，供本地/云端视觉模型识别。"""
    ext = file_path.suffix.lower()
    try:
        if ext in IMAGE_EXTS:
            from PIL import Image

            with Image.open(file_path) as img:
                return [_pil_to_jpeg_b64(img, max_side=max_side)]
        if ext == ".pdf":
            import pymupdf
            from PIL import Image

            images: list[str] = []
            with pymupdf.open(str(file_path)) as doc:
                for page_idx in range(min(max_pages, len(doc))):
                    pix = doc[page_idx].get_pixmap(dpi=150, alpha=False)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    images.append(_pil_to_jpeg_b64(img, max_side=max_side))
            return images
    except Exception:
        return []
    return []


def _extract_pdf(file_path: Path, max_chars: int) -> str:
    import pymupdf

    chunks: list[str] = []
    total = 0
    with pymupdf.open(str(file_path)) as doc:
        meta_title = (doc.metadata or {}).get("title") or ""
        if meta_title.strip():
            line = f"[PDF元数据标题] {meta_title.strip()}"
            chunks.append(line)
            total += len(line)
        for page_idx in range(min(4, len(doc))):
            text = (doc[page_idx].get_text("text") or "").strip()
            if text:
                chunks.append(f"[第{page_idx + 1}页]\n{text}")
                total += len(text)
                if total >= max_chars:
                    break
    return "\n".join(chunks)[:max_chars]


def _extract_docx(file_path: Path, max_chars: int) -> str:
    from docx import Document

    doc = Document(str(file_path))
    chunks: list[str] = []
    total = 0

    table_lines: list[str] = []
    for table in doc.tables[:3]:
        for row in table.rows[:12]:
            cells = []
            seen_cell = set()
            for cell in row.cells:
                ct = re.sub(r"\s+", " ", cell.text.strip())
                if ct and ct not in seen_cell:
                    seen_cell.add(ct)
                    cells.append(ct)
            if cells:
                table_lines.append(" | ".join(cells))
    if table_lines:
        block = "[封面/表格信息]\n" + "\n".join(table_lines[:20])
        chunks.append(block)
        total += len(block)

    para_lines: list[str] = []
    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            para_lines.append(t)
            total += len(t)
            if total >= max_chars:
                break
    if para_lines:
        chunks.append("[正文片段]\n" + "\n".join(para_lines))

    return "\n\n".join(chunks)[:max_chars]


def _extract_pptx(file_path: Path, max_chars: int) -> str:
    chunks: list[str] = []
    total = 0
    with zipfile.ZipFile(file_path, "r") as zf:
        slide_names = sorted(
            [n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)],
            key=lambda s: int(re.search(r"slide(\d+)\.xml$", s).group(1)),  # type: ignore[union-attr]
        )
        for idx, sname in enumerate(slide_names[:6], start=1):
            xml_bytes = zf.read(sname)
            root = ET.fromstring(xml_bytes)
            texts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
            if texts:
                line = f"[第{idx}页PPT] " + " ".join(texts)
                chunks.append(line)
                total += len(line)
                if total >= max_chars:
                    break
    return "\n".join(chunks)[:max_chars]


def _extract_plain(file_path: Path, max_chars: int) -> str:
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            with file_path.open("r", encoding=enc, errors="strict") as f:
                return f.read(max_chars)
        except Exception:
            continue
    return ""
