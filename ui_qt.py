"""深色毛玻璃科技风 PyQt6 桌面小组件 + 统一风格单文件确认 / 批量总览表 / 运行状态面板。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QCursor, QDragEnterEvent, QDropEvent, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from classifier import STANDARD_SUBDIRS, sanitize_filename, sanitize_folder_name
from models import ClassifyResult, ConfirmDecision
from platform_utils import open_in_file_manager


DARK_DIALOG_QSS = """
QDialog, QWidget#CardRoot {
    background: transparent;
}
QFrame#GlassCard {
    background-color: rgba(15, 23, 42, 238);
    border: 1px solid rgba(148, 163, 184, 58);
    border-radius: 16px;
}
QLabel {
    color: #E2E8F0;
    font-family: "Microsoft YaHei UI";
}
QLabel#MutedLabel {
    color: #94A3B8;
    font-size: 12px;
}
QLabel#FieldLabel {
    color: #CBD5E1;
    font-size: 12px;
    font-weight: 600;
}
QComboBox, QLineEdit {
    background-color: rgba(30, 41, 59, 220);
    color: #F8FAFC;
    border: 1px solid rgba(100, 116, 139, 110);
    border-radius: 8px;
    padding: 6px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
    selection-background-color: #2563EB;
}
QComboBox:focus, QLineEdit:focus {
    border: 1px solid #38BDF8;
    background-color: rgba(30, 41, 59, 255);
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid #334155;
    selection-background-color: #1D4ED8;
    outline: 0;
}
QPushButton#PrimaryBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #0EA5E9);
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 7px 16px;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3B82F6, stop:1 #38BDF8);
}
QPushButton#SecondaryBtn {
    background-color: rgba(51, 65, 85, 190);
    color: #E2E8F0;
    border: 1px solid rgba(100, 116, 139, 80);
    border-radius: 8px;
    padding: 7px 14px;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
}
QPushButton#SecondaryBtn:hover {
    background-color: rgba(71, 85, 105, 220);
    color: #FFFFFF;
}
QPushButton#GhostBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 6px;
    padding: 4px 8px;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
}
QPushButton#GhostBtn:hover {
    background-color: rgba(148, 163, 184, 38);
    color: #F8FAFC;
}
QProgressBar {
    background-color: rgba(30, 41, 59, 180);
    border: none;
    border-radius: 2px;
    height: 4px;
}
QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3B82F6, stop:1 #38BDF8);
    border-radius: 2px;
}
QTableWidget {
    background-color: rgba(15, 23, 42, 200);
    alternate-background-color: rgba(30, 41, 59, 120);
    color: #E2E8F0;
    gridline-color: rgba(51, 65, 85, 110);
    border: 1px solid rgba(71, 85, 105, 100);
    border-radius: 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
    selection-background-color: rgba(37, 99, 235, 120);
    selection-color: #FFFFFF;
    outline: 0;
}
QHeaderView::section {
    background-color: rgba(30, 41, 59, 230);
    color: #94A3B8;
    padding: 7px 8px;
    border: none;
    border-bottom: 1px solid rgba(71, 85, 105, 120);
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
    font-weight: 600;
}
QMenu {
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 4px;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
}
QMenu::item {
    padding: 6px 18px 6px 12px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: #1D4ED8;
    color: #FFFFFF;
}
QMenu::separator {
    height: 1px;
    background: #1E293B;
    margin: 4px 8px;
}
"""


def create_app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(4, 4, 56, 56, 14, 14)
    p.fillPath(path, QColor("#2563EB"))
    inner = QPainterPath()
    inner.addRoundedRect(16, 14, 32, 36, 5, 5)
    p.fillPath(inner, QColor("#FFFFFF"))
    p.fillRect(22, 22, 20, 4, QColor("#2563EB"))
    p.fillRect(22, 31, 20, 4, QColor("#60A5FA"))
    p.fillRect(22, 40, 14, 4, QColor("#38BDF8"))
    p.end()
    return QIcon(pix)


def _apply_shadow(widget: QWidget, blur: int = 28, alpha: int = 155) -> None:
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, 6)
    shadow.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(shadow)


class DropZoneArea(QFrame):
    """卡片中央可拖拽 + 可点击选文件的科技蓝发光投递区。"""

    files_dropped = pyqtSignal(list)
    clicked = pyqtSignal()

    def __init__(self, allowed_exts: set[str], parent: QWidget | None = None):
        super().__init__(parent)
        self.allowed_exts = allowed_exts
        self.setAcceptDrops(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setObjectName("DropArea")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.icon_lbl = QLabel("✦")
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setStyleSheet("font-size: 24px; color: #38BDF8; background: transparent;")
        lay.addWidget(self.icon_lbl)

        self.main_lbl = QLabel("拖拽文档 / 笔记 / 截图到这里")
        self.main_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_lbl.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #F1F5F9; background: transparent;")
        lay.addWidget(self.main_lbl)

        self.sub_lbl = QLabel("PDF · Word · PPT · MD · 图片（点击或拖入）")
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub_lbl.setStyleSheet("font-size: 10px; color: #94A3B8; background: transparent;")
        lay.addWidget(self.sub_lbl)

        self._set_idle_style()

    def _set_idle_style(self) -> None:
        self.setStyleSheet(
            """
            QFrame#DropArea {
                background-color: rgba(30, 41, 59, 138);
                border: 1.5px dashed rgba(96, 165, 250, 120);
                border-radius: 12px;
            }
            QFrame#DropArea:hover {
                background-color: rgba(30, 58, 138, 95);
                border: 1.5px dashed rgba(56, 189, 248, 200);
            }
            """
        )
        self.icon_lbl.setText("✦")
        self.icon_lbl.setStyleSheet("font-size: 24px; color: #38BDF8; background: transparent;")
        self.main_lbl.setText("拖拽文档 / 笔记 / 截图到这里")
        self.sub_lbl.setText("PDF · Word · PPT · MD · 图片（点击或拖入）")

    def _set_hover_style(self, count: int) -> None:
        self.setStyleSheet(
            """
            QFrame#DropArea {
                background-color: rgba(14, 165, 233, 56);
                border: 2px solid #38BDF8;
                border-radius: 12px;
            }
            """
        )
        self.icon_lbl.setText("⬇")
        self.icon_lbl.setStyleSheet("font-size: 26px; color: #7DD3FC; background: transparent;")
        self.main_lbl.setText("松手即刻由 AI 识别归档")
        self.sub_lbl.setText(f"检测到 {count} 份支持的文件")

    def _extract_valid_paths(self, mime_data: Any) -> tuple[list[str], int]:
        """提取受支持的文件路径；若拖入小文件夹则安全展开其中最多 50 份受支持学习文件。"""
        if not mime_data.hasUrls():
            return [], 0
        valid: list[str] = []
        unsupported = 0
        for url in mime_data.urls():
            if not url.isLocalFile():
                continue
            p = Path(url.toLocalFile())
            if p.is_file():
                if p.suffix.lower() in self.allowed_exts:
                    valid.append(str(p))
                else:
                    unsupported += 1
            elif p.is_dir():
                # 仅展开顶层内最多 50 份受支持文档，防止误拖大型代码工程
                try:
                    entries = sorted(p.iterdir())
                except OSError:
                    continue
                for sub in entries:
                    if len(valid) >= 50:
                        break
                    if sub.is_file() and sub.suffix.lower() in self.allowed_exts:
                        valid.append(str(sub))
        return valid, unsupported

    def _set_unsupported_style(self) -> None:
        self.setStyleSheet(
            """
            QFrame#DropArea {
                background-color: rgba(234, 88, 12, 38);
                border: 1.5px dashed #FB923C;
                border-radius: 12px;
            }
            """
        )
        self.icon_lbl.setText("⚠")
        self.icon_lbl.setStyleSheet("font-size: 24px; color: #FB923C; background: transparent;")
        self.main_lbl.setText("暂不支持该文件格式")
        self.sub_lbl.setText("仅支持 PDF · Word · PPT · MD · TXT · 常见图片")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        paths, unsupported = self._extract_valid_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._set_hover_style(len(paths))
        elif unsupported > 0:
            event.ignore()
            self._set_unsupported_style()
            QTimer.singleShot(1800, self._set_idle_style)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: Any) -> None:
        self._set_idle_style()

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_idle_style()
        paths, _ = self._extract_valid_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class DropzoneWidget(QWidget):
    """常驻桌面角落的深色毛玻璃科技风小组件卡片。"""

    files_received = pyqtSignal(list)

    def __init__(
        self,
        allowed_exts: set[str],
        state_dir: Path,
        on_open_library: Callable[[], None],
        on_show_status: Callable[[], None],
        on_undo: Callable[[], None],
        on_sync_existing: Callable[[], None],
        on_retry_feishu: Callable[[], None],
        on_edit_config: Callable[[], None],
        on_reload_config: Callable[[], None],
        on_open_log: Callable[[], None],
        on_quit: Callable[[], None],
        on_open_wizard: Callable[[], None] | None = None,
    ):
        super().__init__()
        self.allowed_exts = allowed_exts
        self.pos_file = state_dir / "widget_pos.json"
        self._drag_pos: QPoint | None = None
        self._pinned = True

        self._callbacks = {
            "open_library": on_open_library,
            "show_status": on_show_status,
            "undo": on_undo,
            "sync_existing": on_sync_existing,
            "retry_feishu": on_retry_feishu,
            "edit_config": on_edit_config,
            "reload_config": on_reload_config,
            "open_log": on_open_log,
            "quit": on_quit,
            "open_wizard": on_open_wizard,
        }

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._apply_window_flags()
        self.setStyleSheet(DARK_DIALOG_QSS)
        self.setFixedSize(316, 212)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        self.card = QFrame()
        self.card.setObjectName("GlassCard")
        self.card.setStyleSheet(
            """
            QFrame#GlassCard {
                background-color: rgba(15, 23, 42, 224);
                border: 1px solid rgba(148, 163, 184, 56);
                border-radius: 18px;
            }
            """
        )
        _apply_shadow(self.card, blur=26, alpha=165)
        outer.addWidget(self.card)

        card_lay = QVBoxLayout(self.card)
        card_lay.setContentsMargins(14, 11, 14, 12)
        card_lay.setSpacing(8)

        # 顶部标题与控制栏（可按住拖动位置）
        header = QHBoxLayout()
        header.setSpacing(6)

        self.dot_lbl = QLabel("●")
        self.dot_lbl.setStyleSheet("color: #10B981; font-size: 10px; background: transparent;")
        header.addWidget(self.dot_lbl)

        title = QLabel("NoteDrop · AI 投递箱")
        title.setStyleSheet("color: #F8FAFC; font-size: 12.5px; font-weight: 700; background: transparent;")
        header.addWidget(title)
        header.addStretch()

        self.pin_btn = QPushButton("置顶")
        self.pin_btn.setFixedSize(40, 22)
        self.pin_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.pin_btn.clicked.connect(self.toggle_pin)
        header.addWidget(self.pin_btn)
        self._update_pin_btn_style()

        lib_btn = QPushButton("📂")
        lib_btn.setObjectName("GhostBtn")
        lib_btn.setFixedSize(26, 24)
        lib_btn.setToolTip("打开本地资料库")
        lib_btn.clicked.connect(on_open_library)
        header.addWidget(lib_btn)

        hide_btn = QPushButton("—")
        hide_btn.setObjectName("GhostBtn")
        hide_btn.setFixedSize(26, 24)
        hide_btn.setToolTip("收起到右下角托盘")
        hide_btn.clicked.connect(self.hide)
        header.addWidget(hide_btn)

        card_lay.addLayout(header)

        # 中间科技蓝毛玻璃投递区
        self.drop_area = DropZoneArea(allowed_exts, self.card)
        self.drop_area.files_dropped.connect(self.files_received.emit)
        self.drop_area.clicked.connect(self._pick_files_dialog)
        card_lay.addWidget(self.drop_area, 1)

        # 纤细进度条（平时隐藏，分析时显示）
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.hide()
        card_lay.addWidget(self.progress)

        # 底部实时状态栏
        footer = QHBoxLayout()
        footer.setSpacing(6)
        self.status_lbl = QLabel("✓ AI 引擎就绪")
        self.status_lbl.setStyleSheet("color: #94A3B8; font-size: 10.5px; background: transparent;")
        footer.addWidget(self.status_lbl, 1)

        status_btn = QPushButton("状态")
        status_btn.setObjectName("GhostBtn")
        status_btn.setFixedHeight(20)
        status_btn.setStyleSheet(
            "QPushButton { color: #38BDF8; font-size: 10.5px; background: transparent; border: none; padding: 0 4px; }"
            "QPushButton:hover { color: #7DD3FC; text-decoration: underline; }"
        )
        status_btn.clicked.connect(on_show_status)
        footer.addWidget(status_btn)
        card_lay.addLayout(footer)

        self._restore_position()

    def _apply_window_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._pinned:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _update_pin_btn_style(self) -> None:
        if self._pinned:
            self.pin_btn.setText("置顶")
            self.pin_btn.setToolTip("当前：始终置顶在所有窗口上方（点击取消置顶）")
            self.pin_btn.setStyleSheet(
                "QPushButton { background-color: rgba(14, 165, 233, 58); color: #7DD3FC;"
                " border: 1px solid rgba(56, 189, 248, 170); border-radius: 6px;"
                " font-family: 'Microsoft YaHei UI'; font-size: 10.5px; font-weight: 600; padding: 0 4px; }"
                "QPushButton:hover { background-color: rgba(14, 165, 233, 95); color: #FFFFFF; }"
            )
        else:
            self.pin_btn.setText("普通")
            self.pin_btn.setToolTip("当前：普通层级，不遮挡其他窗口（点击恢复始终置顶）")
            self.pin_btn.setStyleSheet(
                "QPushButton { background-color: rgba(51, 65, 85, 110); color: #94A3B8;"
                " border: 1px solid rgba(100, 116, 139, 90); border-radius: 6px;"
                " font-family: 'Microsoft YaHei UI'; font-size: 10.5px; padding: 0 4px; }"
                "QPushButton:hover { background-color: rgba(71, 85, 105, 170); color: #E2E8F0; }"
            )

    def _apply_native_topmost(self, enable: bool) -> None:
        """同步切换 Qt WindowStaysOnTopHint 与 64 位 Win32 WS_EX_TOPMOST 标志位。"""
        pos = self.pos()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enable)
        self.move(pos)
        self.show()

        if os.name == "nt":
            try:
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                user32.SetWindowPos.argtypes = [
                    wintypes.HWND,
                    wintypes.HWND,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_uint,
                ]
                user32.SetWindowPos.restype = wintypes.BOOL

                hwnd = wintypes.HWND(int(self.winId()))
                insert_after = wintypes.HWND(-1 if enable else -2)
                SWP_NOMOVE = 0x0002
                SWP_NOSIZE = 0x0001
                SWP_NOACTIVATE = 0x0010
                SWP_FRAMECHANGED = 0x0020
                user32.SetWindowPos(
                    hwnd,
                    insert_after,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
                )
                if not enable:
                    # 再沉到窗口 Z 序底部，立刻让出前台应用遮挡
                    user32.SetWindowPos(
                        hwnd,
                        wintypes.HWND(1),  # HWND_BOTTOM
                        0,
                        0,
                        0,
                        0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                    )
            except Exception:
                pass

    def toggle_pin(self) -> None:
        self._pinned = not self._pinned
        self._update_pin_btn_style()
        self._apply_native_topmost(self._pinned)
        self._save_position()
        if self._pinned:
            self.set_status("✓ 已开启「始终置顶」（浮在最前方便拖拽）", "#38BDF8")
        else:
            self.set_status("✓ 已取消置顶（切其他窗口时不再遮挡）", "#94A3B8")

    def set_status(self, text: str, dot_color: str = "#10B981", progress: tuple[int, int] | None = None) -> None:
        self.status_lbl.setText(text)
        self.dot_lbl.setStyleSheet(f"color: {dot_color}; font-size: 10px; background: transparent;")
        if progress is not None:
            cur, total = progress
            self.progress.setMaximum(max(1, total))
            self.progress.setValue(cur)
            self.progress.show()
        else:
            self.progress.hide()

    def _pick_files_dialog(self) -> None:
        exts = " ".join(f"*{e}" for e in sorted(self.allowed_exts))
        start_dir = Path.home() / "Desktop"
        if not start_dir.exists():
            start_dir = Path.home()
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择要智能归档的文档或图片",
            str(start_dir),
            f"支持的文档与图片 ({exts})",
        )
        if files:
            self.files_received.emit(files)

    def _restore_position(self) -> None:
        screen = self.screen().availableGeometry()
        default_x = screen.right() - self.width() - 18
        default_y = screen.bottom() - self.height() - 18
        if self.pos_file.exists():
            try:
                data = json.loads(self.pos_file.read_text(encoding="utf-8"))
                if "pinned" in data:
                    self._pinned = bool(data["pinned"])
                    self._apply_window_flags()
                    self._update_pin_btn_style()
                x = int(data.get("x", default_x))
                y = int(data.get("y", default_y))
                x = max(screen.left(), min(x, screen.right() - 80))
                y = max(screen.top(), min(y, screen.bottom() - 80))
                self.move(x, y)
                return
            except Exception:
                pass
        self.move(default_x, default_y)

    def _save_position(self) -> None:
        try:
            self.pos_file.parent.mkdir(parents=True, exist_ok=True)
            self.pos_file.write_text(
                json.dumps({"x": self.x(), "y": self.y(), "pinned": self._pinned}),
                encoding="utf-8",
            )
        except Exception:
            pass

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: Any) -> None:
        if self._drag_pos is not None:
            self._drag_pos = None
            self._save_position()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)
        menu.addAction("📂 打开本地资料库", self._callbacks["open_library"])
        menu.addAction("📊 检查 AI 模型与飞书状态", self._callbacks["show_status"])
        menu.addSeparator()
        menu.addAction("↩️ 撤销上一次归档", self._callbacks["undo"])
        menu.addAction("☁️ 补传存量文件到飞书队列", self._callbacks["sync_existing"])
        menu.addAction("🔄 立即重试失败的飞书任务", self._callbacks["retry_feishu"])
        menu.addSeparator()
        if self._callbacks.get("open_wizard"):
            menu.addAction("🧭 更改存放目录 / AI 设置", self._callbacks["open_wizard"])
        menu.addAction("⚙️ 编辑分类规则 (config.yaml)", self._callbacks["edit_config"])
        menu.addAction("📋 查看运行日志", self._callbacks["open_log"])
        menu.addAction("♻️ 重载配置", self._callbacks["reload_config"])
        menu.addSeparator()
        menu.addAction("收起到右下角托盘", self.hide)
        menu.addAction("退出程序", self._callbacks["quit"])
        menu.exec(global_pos)


class SingleConfirmDialog(QDialog):
    """深色毛玻璃单文件轻确认弹窗（5秒倒计时自动确认 / 新课程手动确认）。"""

    def __init__(
        self,
        file_path: Path,
        cls: ClassifyResult,
        catalog: dict[str, list[str]],
        auto_confirm_seconds: int = 5,
        require_manual_for_new: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.file_path = file_path
        self.cls = cls
        self.catalog = catalog
        self._drag_pos: QPoint | None = None

        self.need_manual = (
            (cls.is_new_course and require_manual_for_new)
            or cls.is_uncertain
            or auto_confirm_seconds <= 0
        )
        self._paused = self.need_manual
        self._total_ms = max(1, int(auto_confirm_seconds)) * 1000
        self._left_ms = self._total_ms

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(DARK_DIALOG_QSS)
        self.setFixedWidth(500)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setObjectName("GlassCard")
        _apply_shadow(card)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)

        # 顶部横幅
        if cls.is_new_course:
            badge_color, badge_bg = "#FB923C", "rgba(234, 88, 12, 42)"
            badge_text = "✨ AI 建议新建分类目录 · 请手动确认"
        elif cls.is_uncertain:
            badge_color, badge_bg = "#FACC15", "rgba(202, 138, 4, 42)"
            badge_text = "⚠ 置信度偏低 · 请手动核对分类"
        else:
            badge_color, badge_bg = "#38BDF8", "rgba(14, 165, 233, 38)"
            badge_text = f"✦ AI 已完成识别 · {cls.doc_type}"

        badge = QLabel(badge_text)
        badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_color}; padding: 7px 12px;"
            "border-radius: 9px; font-size: 12.5px; font-weight: 700;"
        )
        lay.addWidget(badge)

        # 原文件与千问理由
        orig_lbl = QLabel(f"原文件：{file_path.name}")
        orig_lbl.setWordWrap(True)
        orig_lbl.setStyleSheet("color: #F1F5F9; font-size: 12px;")
        lay.addWidget(orig_lbl)

        reason_lbl = QLabel(f"判断依据：{cls.reason}（置信度 {int(cls.confidence * 100)}%）")
        reason_lbl.setObjectName("MutedLabel")
        reason_lbl.setWordWrap(True)
        lay.addWidget(reason_lbl)

        # 表单区
        existing_courses = list(catalog.keys())
        course_opts = list(dict.fromkeys(([cls.course] if cls.course else []) + existing_courses + ["00-待确认"]))

        self.course_cb = QComboBox()
        self.course_cb.setEditable(True)
        self.course_cb.addItems(course_opts)
        self.course_cb.setCurrentText(cls.course)

        self.subdir_cb = QComboBox()
        self.subdir_cb.setEditable(True)
        self._refresh_subdirs(cls.course, cls.subdir)

        self.filename_ed = QLineEdit(cls.suggested_filename)

        def add_row(label_text: str, widget: QWidget, extra_btn: QPushButton | None = None) -> None:
            r = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setObjectName("FieldLabel")
            lbl.setFixedWidth(72)
            r.addWidget(lbl)
            r.addWidget(widget, 1)
            if extra_btn:
                r.addWidget(extra_btn)
            lay.addLayout(r)

        add_row("归属分类", self.course_cb)
        add_row("子目录", self.subdir_cb)

        restore_btn = QPushButton("用原名")
        restore_btn.setObjectName("SecondaryBtn")
        restore_btn.setFixedWidth(68)
        restore_btn.clicked.connect(self._restore_orig)
        add_row("保存文件名", self.filename_ed, restore_btn)

        self.new_hint = QLabel("")
        self.new_hint.setStyleSheet("color: #FB923C; font-size: 11.5px; font-weight: 600;")
        lay.addWidget(self.new_hint)

        # 倒计时进度条
        self.timer_bar = QProgressBar()
        self.timer_bar.setTextVisible(False)
        self.timer_bar.setMaximum(self._total_ms)
        self.timer_bar.setValue(self._total_ms)
        if self.need_manual:
            self.timer_bar.hide()
        lay.addWidget(self.timer_bar)

        # 底部操作区
        foot = QHBoxLayout()
        self.status_lbl = QLabel(
            "请核对后点击确认" if self.need_manual else f"{auto_confirm_seconds} 秒后自动归档（移入鼠标暂停）"
        )
        self.status_lbl.setObjectName("MutedLabel")
        foot.addWidget(self.status_lbl, 1)

        cancel_btn = QPushButton("暂不处理")
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        foot.addWidget(cancel_btn)

        ok_btn = QPushButton("确认新建并归档" if cls.is_new_course else "立即归档")
        ok_btn.setObjectName("PrimaryBtn")
        ok_btn.clicked.connect(self.accept)
        ok_btn.setDefault(True)
        foot.addWidget(ok_btn)
        lay.addLayout(foot)

        self.course_cb.currentTextChanged.connect(self._on_course_changed)
        self.subdir_cb.currentTextChanged.connect(self._pause_timer)
        self.filename_ed.textEdited.connect(self._pause_timer)
        self._update_new_hint()

        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)
        if not self.need_manual:
            self._timer.start()

        self.adjustSize()
        scr = self.screen().availableGeometry()
        self.move(scr.right() - self.width() - 22, scr.bottom() - self.height() - 22)

    def _refresh_subdirs(self, course: str, current: str) -> None:
        self.subdir_cb.blockSignals(True)
        self.subdir_cb.clear()
        opts = list(dict.fromkeys(([current] if current else []) + self.catalog.get(course, []) + STANDARD_SUBDIRS + [""]))
        self.subdir_cb.addItems(opts)
        self.subdir_cb.setCurrentText(current)
        self.subdir_cb.blockSignals(False)

    def _on_course_changed(self, text: str) -> None:
        self._pause_timer()
        self._refresh_subdirs(text.strip(), self.subdir_cb.currentText().strip())
        self._update_new_hint()

    def _update_new_hint(self) -> None:
        c = self.course_cb.currentText().strip()
        if c and c not in self.catalog and c != "00-待确认":
            self.new_hint.setText(f"✨ 将新建本地与飞书课程目录：{c}")
            self.new_hint.show()
        else:
            self.new_hint.hide()

    def _restore_orig(self) -> None:
        self._pause_timer()
        self.filename_ed.setText(self.file_path.name)

    def _pause_timer(self, *_args: Any) -> None:
        if not self._paused:
            self._paused = True
            self._timer.stop()
            self.timer_bar.hide()
            self.status_lbl.setText("已暂停倒计时，确认后点击「立即归档」")

    def enterEvent(self, event: Any) -> None:
        self._pause_timer()
        super().enterEvent(event)

    def _tick(self) -> None:
        if self._paused:
            return
        self._left_ms -= 100
        if self._left_ms <= 0:
            self._timer.stop()
            self.accept()
            return
        self.timer_bar.setValue(self._left_ms)
        sec = (self._left_ms + 999) // 1000
        self.status_lbl.setText(f"{sec} 秒后自动归档并同步飞书（移入鼠标暂停）")

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event: Any) -> None:
        self._drag_pos = None


    def done(self, r: int) -> None:
        # 任何关闭路径（accept / reject / Esc）都立即停止倒计时器，防止泄漏
        if hasattr(self, "_timer") and self._timer.isActive():
            self._timer.stop()
        super().done(r)

    def get_decision(self, accepted: bool) -> ConfirmDecision:
        final_course = sanitize_folder_name(self.course_cb.currentText()) or "00-待确认"
        final_subdir = sanitize_folder_name(self.subdir_cb.currentText())
        final_filename = sanitize_filename(self.filename_ed.text(), self.file_path.suffix.lower())
        is_new = final_course not in self.catalog and final_course != "00-待确认"
        return ConfirmDecision(
            confirmed=accepted,
            course=final_course,
            subdir=final_subdir,
            filename=final_filename,
            create_new_course=is_new,
        )


class BatchConfirmDialog(QDialog):
    """深色毛玻璃批量总览确认窗口（类似 llama-fs 体验）。"""

    def __init__(
        self,
        items: list[tuple[Path, ClassifyResult]],
        catalog: dict[str, list[str]],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.catalog = catalog
        self._drag_pos: QPoint | None = None
        self._syncing_editor = False
        self._current_row = 0

        self.rows: list[dict[str, Any]] = [
            {
                "path": p,
                "cls": cls,
                "checked": True,
                "course": cls.course,
                "subdir": cls.subdir,
                "filename": cls.suggested_filename,
            }
            for p, cls in items
        ]

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(DARK_DIALOG_QSS)
        self.resize(980, 600)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setObjectName("GlassCard")
        _apply_shadow(card)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)

        new_cnt = sum(1 for r in self.rows if r["cls"].is_new_course)
        unc_cnt = sum(1 for r in self.rows if r["cls"].is_uncertain)
        extra = []
        if new_cnt:
            extra.append(f"{new_cnt} 份建议新建分类")
        if unc_cnt:
            extra.append(f"{unc_cnt} 份建议核对")
        extra_str = f" · {'，'.join(extra)}" if extra else " · 点击任意行即可在下方实时微调"

        top = QHBoxLayout()
        banner = QLabel(f"📚 AI 批量分析总览（共 {len(self.rows)} 份）{extra_str}")
        banner.setStyleSheet(
            f"color: {'#FB923C' if new_cnt else '#38BDF8'}; font-size: 13.5px; font-weight: 700;"
        )
        top.addWidget(banner, 1)
        close_btn = QPushButton("✕")
        close_btn.setObjectName("GhostBtn")
        close_btn.setFixedSize(28, 28)
        close_btn.clicked.connect(self.reject)
        top.addWidget(close_btn)
        lay.addLayout(top)

        # 表格
        self.table = QTableWidget(len(self.rows), 6)
        self.table.setHorizontalHeaderLabels(["选", "原文件名", "归属分类", "子目录", "保存文件名（已补标题）", "AI 判断依据"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 42)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, 170)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, 165)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(3, 140)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(4, 210)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)

        self._checkboxes: list[QCheckBox] = []
        for idx, r in enumerate(self.rows):
            cb_wrap = QWidget()
            cb_lay = QHBoxLayout(cb_wrap)
            cb_lay.setContentsMargins(0, 0, 0, 0)
            cb_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb = QCheckBox()
            cb.setChecked(True)
            cb.stateChanged.connect(lambda state, i=idx: self._on_check_changed(i, state))
            cb_lay.addWidget(cb)
            self._checkboxes.append(cb)
            self.table.setCellWidget(idx, 0, cb_wrap)
            for col in range(1, 6):
                self.table.setItem(idx, col, QTableWidgetItem(""))
            self._refresh_row(idx)

        self.table.currentCellChanged.connect(self._on_row_selected)
        lay.addWidget(self.table, 1)

        # 底部微调区
        ed_frame = QFrame()
        ed_frame.setStyleSheet(
            "QFrame { background-color: rgba(30, 41, 59, 130); border: 1px solid rgba(71, 85, 105, 90); border-radius: 10px; }"
        )
        ed_lay = QVBoxLayout(ed_frame)
        ed_lay.setContentsMargins(12, 10, 12, 10)
        ed_lay.setSpacing(8)

        row1 = QHBoxLayout()
        lbl1 = QLabel("归属分类")
        lbl1.setObjectName("FieldLabel")
        row1.addWidget(lbl1)
        self.ed_course = QComboBox()
        self.ed_course.setEditable(True)
        all_courses = list(dict.fromkeys([r["course"] for r in self.rows if r["course"]] + list(catalog.keys()) + ["00-待确认"]))
        self.ed_course.addItems(all_courses)
        row1.addWidget(self.ed_course, 1)

        lbl2 = QLabel("子目录")
        lbl2.setObjectName("FieldLabel")
        row1.addWidget(lbl2)
        self.ed_subdir = QComboBox()
        self.ed_subdir.setEditable(True)
        row1.addWidget(self.ed_subdir, 1)
        ed_lay.addLayout(row1)

        row2 = QHBoxLayout()
        lbl3 = QLabel("保存文件名")
        lbl3.setObjectName("FieldLabel")
        row2.addWidget(lbl3)
        self.ed_filename = QLineEdit()
        row2.addWidget(self.ed_filename, 1)
        restore_btn = QPushButton("还原原名")
        restore_btn.setObjectName("SecondaryBtn")
        restore_btn.clicked.connect(self._restore_current_name)
        row2.addWidget(restore_btn)
        ed_lay.addLayout(row2)
        lay.addWidget(ed_frame)

        self.ed_course.currentTextChanged.connect(self._apply_editor)
        self.ed_subdir.currentTextChanged.connect(self._apply_editor)
        self.ed_filename.textEdited.connect(self._apply_editor)

        # 底部按钮栏
        foot = QHBoxLayout()
        sel_all_btn = QPushButton("全选")
        sel_all_btn.setObjectName("SecondaryBtn")
        sel_all_btn.clicked.connect(lambda: self._set_all_checked(True))
        foot.addWidget(sel_all_btn)

        sel_none_btn = QPushButton("全不选")
        sel_none_btn.setObjectName("SecondaryBtn")
        sel_none_btn.clicked.connect(lambda: self._set_all_checked(False))
        foot.addWidget(sel_none_btn)

        tip = QLabel("点击归档后本地 0.1 秒完成，飞书在后台队列自动异步同步")
        tip.setObjectName("MutedLabel")
        foot.addWidget(tip, 1)

        cancel_btn = QPushButton("全部暂不处理")
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        foot.addWidget(cancel_btn)

        self.ok_btn = QPushButton()
        self.ok_btn.setObjectName("PrimaryBtn")
        self.ok_btn.clicked.connect(self.accept)
        foot.addWidget(self.ok_btn)
        lay.addLayout(foot)

        if self.rows:
            self.table.selectRow(0)
            self._load_editor(0)
        self._refresh_ok_btn()

        scr = self.screen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)

    def _refresh_row(self, idx: int) -> None:
        r = self.rows[idx]
        c = r["course"].strip()
        is_new = bool(c and c not in self.catalog and c != "00-待确认")
        c_disp = f"✨ {c}" if is_new else c
        vals = [r["path"].name, c_disp, r["subdir"], r["filename"], r["cls"].reason]
        for col, text in enumerate(vals, start=1):
            it = self.table.item(idx, col)
            it.setText(text)
            if not r["checked"]:
                it.setForeground(QColor("#64748B"))
                it.setBackground(QColor(0, 0, 0, 0))
            elif is_new:
                it.setForeground(QColor("#FDBA74"))
                it.setBackground(QColor(234, 88, 12, 36))
            elif r["cls"].is_uncertain or c == "00-待确认":
                it.setForeground(QColor("#FDE047"))
                it.setBackground(QColor(202, 138, 4, 30))
            else:
                it.setForeground(QColor("#E2E8F0"))
                it.setBackground(QColor(0, 0, 0, 0))

    def _on_check_changed(self, idx: int, state: int) -> None:
        self.rows[idx]["checked"] = state == Qt.CheckState.Checked.value
        self._refresh_row(idx)
        self._refresh_ok_btn()

    def _set_all_checked(self, val: bool) -> None:
        for i, cb in enumerate(self._checkboxes):
            cb.setChecked(val)
            self.rows[i]["checked"] = val
            self._refresh_row(i)
        self._refresh_ok_btn()

    def _refresh_ok_btn(self) -> None:
        cnt = sum(1 for r in self.rows if r["checked"])
        self.ok_btn.setText(f"一键归档已勾选 ({cnt}/{len(self.rows)}) 并后台同步飞书")

    def _on_row_selected(self, row: int, *_args: Any) -> None:
        if 0 <= row < len(self.rows):
            self._load_editor(row)

    def _load_editor(self, idx: int) -> None:
        self._syncing_editor = True
        self._current_row = idx
        r = self.rows[idx]
        self.ed_course.setCurrentText(r["course"])
        self.ed_subdir.clear()
        opts = list(dict.fromkeys(([r["subdir"]] if r["subdir"] else []) + self.catalog.get(r["course"], []) + STANDARD_SUBDIRS + [""]))
        self.ed_subdir.addItems(opts)
        self.ed_subdir.setCurrentText(r["subdir"])
        self.ed_filename.setText(r["filename"])
        self._syncing_editor = False

    def _apply_editor(self, *_args: Any) -> None:
        if self._syncing_editor:
            return
        r = self.rows[self._current_row]
        old_course = r["course"]
        new_course = self.ed_course.currentText().strip()
        r["course"] = new_course

        # 课程切换时实时联动刷新子目录下拉选项
        if new_course != old_course:
            self._syncing_editor = True
            cur_sub = self.ed_subdir.currentText().strip()
            course_subs = self.catalog.get(new_course, [])
            opts = list(dict.fromkeys(([cur_sub] if cur_sub else []) + course_subs + STANDARD_SUBDIRS + [""]))
            self.ed_subdir.clear()
            self.ed_subdir.addItems(opts)
            self.ed_subdir.setCurrentText(cur_sub)
            self._syncing_editor = False

        r["subdir"] = self.ed_subdir.currentText().strip()
        r["filename"] = self.ed_filename.text().strip()
        self._refresh_row(self._current_row)

    def _restore_current_name(self) -> None:
        r = self.rows[self._current_row]
        self.ed_filename.setText(r["path"].name)
        self._apply_editor()

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event: Any) -> None:
        self._drag_pos = None

    def get_decisions(self, accepted: bool) -> list[tuple[Path, ConfirmDecision]]:
        out: list[tuple[Path, ConfirmDecision]] = []
        for r in self.rows:
            p: Path = r["path"]
            c = sanitize_folder_name(r["course"]) or "00-待确认"
            sub = sanitize_folder_name(r["subdir"])
            fn = sanitize_filename(r["filename"], p.suffix.lower())
            is_new = c not in self.catalog and c != "00-待确认"
            out.append((p, ConfirmDecision(bool(accepted and r["checked"]), c, sub, fn, is_new)))
        return out


class StatusDialog(QDialog):
    """深色毛玻璃运行状态仪表盘弹窗。"""

    def __init__(
        self,
        inbox_dir: str,
        target_root: str,
        indexed_count: int,
        ollama_ok: bool,
        ollama_msg: str,
        gpu_state: str,
        feishu_ok: bool,
        feishu_msg: str,
        queue_stats: dict[str, int],
        last_record: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._drag_pos: QPoint | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(DARK_DIALOG_QSS)
        self.setFixedWidth(500)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setObjectName("GlassCard")
        _apply_shadow(card)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)

        all_ok = ollama_ok and feishu_ok
        badge = QLabel("● 运行状态正常 · 全部引擎在线" if all_ok else "● 部分组件异常 · 请查看下方详情")
        badge.setStyleSheet(
            f"background-color: {'rgba(16, 185, 129, 36)' if all_ok else 'rgba(239, 68, 68, 42)'};"
            f"color: {'#34D399' if all_ok else '#F87171'}; padding: 7px 12px; border-radius: 9px; font-size: 12.5px; font-weight: 700;"
        )
        lay.addWidget(badge)

        def add_info(label: str, val: str, color: str = "#E2E8F0") -> None:
            r = QHBoxLayout()
            l1 = QLabel(label)
            l1.setObjectName("FieldLabel")
            l1.setFixedWidth(86)
            l1.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            l2 = QLabel(val)
            l2.setWordWrap(True)
            l2.setStyleSheet(f"color: {color}; font-size: 12px;")
            r.addWidget(l1)
            r.addWidget(l2, 1)
            lay.addLayout(r)

        add_info("本地资料库", f"{target_root}（已索引 {indexed_count} 份去重指纹）")
        add_info("AI 引擎", f"{'✓ ' if ollama_ok else '✗ '}{ollama_msg}\n{gpu_state}", "#34D399" if ollama_ok else "#F87171")
        add_info("飞书云空间", f"{'✓ ' if feishu_ok else '✗ '}{feishu_msg}", "#34D399" if feishu_ok else "#F87171")

        q_txt = (
            f"上传中 {queue_stats.get('uploading', 0)} · 待传 {queue_stats.get('pending', 0)}"
            f" · 自动重试中 {queue_stats.get('retrying', 0)} · 失败 {queue_stats.get('failed', 0)}"
            f" · 近期完成 {queue_stats.get('done', 0)}"
        )
        add_info("飞书异步队列", q_txt, "#38BDF8" if queue_stats.get("failed", 0) == 0 else "#FB923C")

        if last_record:
            last_txt = (
                f"{last_record.get('timestamp', '')}\n"
                f"{last_record.get('filename', '')} → {last_record.get('rel_dir', '')}\n"
                f"飞书：{last_record.get('feishu_msg', '')}"
            )
            add_info("最近归档", last_txt, "#CBD5E1")

        foot = QHBoxLayout()
        btn_lib = QPushButton("打开本地资料库")
        btn_lib.setObjectName("SecondaryBtn")
        btn_lib.clicked.connect(lambda: open_in_file_manager(target_root))
        foot.addWidget(btn_lib)
        foot.addStretch()
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        lay.addLayout(foot)

        self.adjustSize()
        scr = self.screen().availableGeometry()
        self.move(scr.right() - self.width() - 22, scr.bottom() - self.height() - 22)

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event: Any) -> None:
        self._drag_pos = None


class SetupWizardDialog(QDialog):
    """图形配置向导：支持首次初始化，也支持随时修改存放目录、AI 引擎与飞书开关。"""

    def __init__(
        self,
        detected_ollama_models: list[str] | None = None,
        current_config: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._drag_pos: QPoint | None = None
        self.detected_models = detected_ollama_models or []
        cur = current_config or {}
        cur_ai = cur.get("ai", {}) if isinstance(cur.get("ai"), dict) else {}
        cur_fs = cur.get("feishu", {}) if isinstance(cur.get("feishu"), dict) else {}

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(DARK_DIALOG_QSS)
        self.setFixedWidth(540)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        card = QFrame()
        card.setObjectName("GlassCard")
        _apply_shadow(card)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(11)

        title_txt = "✦ NoteDrop AI · 修改存放目录与引擎设置" if current_config else "✦ 欢迎使用 NoteDrop AI · 首次运行快速配置"
        badge = QLabel(title_txt)
        badge.setStyleSheet(
            "background-color: rgba(14, 165, 233, 38); color: #38BDF8; padding: 8px 12px;"
            "border-radius: 9px; font-size: 13px; font-weight: 700;"
        )
        lay.addWidget(badge)

        intro = QLabel("自定义本地存放目录与 AI 模式，保存后写入本地 config.yaml（所有设置仅保存在本机）：")
        intro.setObjectName("MutedLabel")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # 1) 本地资料库目录
        r1 = QHBoxLayout()
        l1 = QLabel("资料存放目录")
        l1.setObjectName("FieldLabel")
        l1.setFixedWidth(90)
        init_dir = str(cur.get("target_root") or (Path.home() / "NoteDrop"))
        self.dir_ed = QLineEdit(init_dir)
        browse_btn = QPushButton("浏览")
        browse_btn.setObjectName("SecondaryBtn")
        browse_btn.setFixedWidth(64)
        browse_btn.clicked.connect(self._browse_dir)
        r1.addWidget(l1)
        r1.addWidget(self.dir_ed, 1)
        r1.addWidget(browse_btn)
        lay.addLayout(r1)

        # 2) AI 推理引擎选择
        r2 = QHBoxLayout()
        l2 = QLabel("AI 分类模式")
        l2.setObjectName("FieldLabel")
        l2.setFixedWidth(90)
        self.provider_cb = QComboBox()
        self.provider_cb.addItems([
            "本地 Ollama（免费离线，推荐）",
            "云端 OpenAI 兼容 API（无独显/轻薄本推荐）",
            "纯本地关键词规则（0 显存 0 API）",
        ])
        r2.addWidget(l2)
        r2.addWidget(self.provider_cb, 1)
        lay.addLayout(r2)

        # 模型参数行
        r3 = QHBoxLayout()
        l3 = QLabel("文本模型")
        l3.setObjectName("FieldLabel")
        l3.setFixedWidth(90)
        self.model_cb = QComboBox()
        self.model_cb.setEditable(True)
        cur_model = str(cur_ai.get("model", "")).strip()
        default_models = list(
            dict.fromkeys(
                ([cur_model] if cur_model else [])
                + self.detected_models
                + ["qwen2.5:3b", "qwen2.5:7b", "qwen2.5:1.5b", "deepseek-chat"]
            )
        )
        self.model_cb.addItems(default_models)
        if cur_model:
            self.model_cb.setCurrentText(cur_model)
        r3.addWidget(l3)
        r3.addWidget(self.model_cb, 1)
        self._model_widgets = [l3, self.model_cb]
        lay.addLayout(r3)

        r4 = QHBoxLayout()
        l4 = QLabel("视觉模型")
        l4.setObjectName("FieldLabel")
        l4.setFixedWidth(90)
        self.vision_cb = QComboBox()
        self.vision_cb.setEditable(True)
        cur_vision = str(cur_ai.get("vision_model", "qwen2.5vl:3b")).strip() if "vision_model" in cur_ai else "qwen2.5vl:3b"
        vision_opts = list(dict.fromkeys(([cur_vision] if cur_vision else []) + ["qwen2.5vl:3b", "", "qwen2.5vl:7b"]))
        self.vision_cb.addItems(vision_opts)
        self.vision_cb.setCurrentText(cur_vision)
        self.vision_cb.setToolTip("用于图片截图和扫描版 PDF；低配电脑可留空以节省资源")
        r4.addWidget(l4)
        r4.addWidget(self.vision_cb, 1)
        self._vision_widgets = [l4, self.vision_cb]
        lay.addLayout(r4)

        r5 = QHBoxLayout()
        l5 = QLabel("API 地址")
        l5.setObjectName("FieldLabel")
        l5.setFixedWidth(90)
        self.api_url_ed = QLineEdit(str(cur_ai.get("api_base_url") or "https://api.deepseek.com/v1"))
        r5.addWidget(l5)
        r5.addWidget(self.api_url_ed, 1)
        self._api_url_widgets = [l5, self.api_url_ed]
        lay.addLayout(r5)

        r6 = QHBoxLayout()
        l6 = QLabel("Key 环境变量")
        l6.setObjectName("FieldLabel")
        l6.setFixedWidth(90)
        self.api_env_ed = QLineEdit(str(cur_ai.get("api_key_env") or "DEEPSEEK_API_KEY"))
        r6.addWidget(l6)
        r6.addWidget(self.api_env_ed, 1)
        self._api_env_widgets = [l6, self.api_env_ed]
        lay.addLayout(r6)

        # 3) 飞书同步开关
        self.feishu_cb = QCheckBox("开启飞书云空间联动（Word/Markdown 自动转在线文档，手机/iPad 直读）")
        self.feishu_cb.setStyleSheet("color: #CBD5E1; font-size: 12px;")
        self.feishu_cb.setChecked(bool(cur_fs.get("enabled", False)))
        lay.addWidget(self.feishu_cb)

        self.hint_lbl = QLabel("提示：如需飞书同步，可按 docs/FEISHU_SETUP.md 完成 lark-cli 扫码授权后开启。")
        self.hint_lbl.setObjectName("MutedLabel")
        self.hint_lbl.setWordWrap(True)
        lay.addWidget(self.hint_lbl)

        foot = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("保存并生效" if current_config else "保存配置并启动")
        ok_btn.setObjectName("PrimaryBtn")
        ok_btn.clicked.connect(self.accept)
        foot.addStretch()
        foot.addWidget(cancel_btn)
        foot.addWidget(ok_btn)
        lay.addLayout(foot)

        self.provider_cb.currentIndexChanged.connect(self._on_provider_changed)
        prov_map = {"ollama": 0, "openai_compatible": 1, "rules_only": 2}
        init_idx = prov_map.get(str(cur_ai.get("provider", "ollama")).lower(), 0)
        if cur_ai and cur_ai.get("enabled") is False:
            init_idx = 2
        self.provider_cb.setCurrentIndex(init_idx)
        self._on_provider_changed(init_idx)

        self.adjustSize()
        scr = self.screen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "选择资料归档存放目录", self.dir_ed.text())
        if chosen:
            self.dir_ed.setText(chosen)

    def _on_provider_changed(self, idx: int) -> None:
        is_ollama = idx == 0
        is_cloud = idx == 1
        is_rules = idx == 2
        for w in self._model_widgets:
            w.setVisible(not is_rules)
        for w in self._vision_widgets:
            w.setVisible(is_ollama)
        for w in self._api_url_widgets + self._api_env_widgets:
            w.setVisible(is_cloud)
        if is_cloud and self.model_cb.currentText().startswith("qwen"):
            self.model_cb.setCurrentText("deepseek-chat")
            self.vision_cb.setCurrentText("")
        elif is_ollama and self.model_cb.currentText() == "deepseek-chat":
            self.model_cb.setCurrentText(self.detected_models[0] if self.detected_models else "qwen2.5:3b")
        self.adjustSize()

    def build_overrides(self) -> dict[str, Any]:
        idx = self.provider_cb.currentIndex()
        provider = ["ollama", "openai_compatible", "rules_only"][idx]
        target = self.dir_ed.text().strip() or str(Path.home() / "NoteDrop")
        return {
            "target_root": target,
            "inbox_dir": "",
            "ai": {
                "enabled": provider != "rules_only",
                "provider": provider,
                "model": self.model_cb.currentText().strip() or "qwen2.5:3b",
                "vision_model": self.vision_cb.currentText().strip() if provider == "ollama" else "",
                "api_base_url": self.api_url_ed.text().strip(),
                "api_key_env": self.api_env_ed.text().strip(),
            },
            "feishu": {
                "enabled": bool(self.feishu_cb.isChecked()),
            },
        }

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event: Any) -> None:
        self._drag_pos = None

