"""核心共享数据模型，解耦 UI、分类器与归档引擎。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class ClassifyResult:
    course: str
    subdir: str
    rel_dir: str
    doc_type: str
    suggested_filename: str
    confidence: float
    reason: str
    is_new_course: bool = False
    is_uncertain: bool = False
    used_ai: bool = False


@dataclass
class ConfirmDecision:
    confirmed: bool
    course: str
    subdir: str
    filename: str
    create_new_course: bool


@dataclass
class PreparedFile:
    file_path: Path
    md5: str
    cls: ClassifyResult


@dataclass
class ArchiveRecord:
    timestamp: str
    filename: str
    original_filename: str
    source_path: str
    dest_path: str
    rel_dir: str
    course: str
    doc_type: str
    reason: str
    md5: str
    status: str  # "archived" | "duplicate" | "undone" | "cancelled"
    feishu_mode: str = ""
    feishu_ok: bool = False
    feishu_url: str = ""
    feishu_msg: str = ""
