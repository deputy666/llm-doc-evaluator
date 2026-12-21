# -*- coding: utf-8 -*-
"""
desktop_app.py
大模型生成文档评估系统 —— PySide6 桌面软件（PRD F-008）。

功能：
    - 文本输入 / 上传文件（上传文件会复制保存到 uploads/ 目录）；
    - 接入 core 解析与评估引擎，不内置默认模型，模型 / API 地址 / Key 均由用户自行添加；
    - 配置仅保存在本机，API Key 经 Windows DPAPI 加密后写入本地配置文件，界面只显示掩码；
    - 评估结果在软件内以评分环、维度卡片与改进建议展示。

运行：
    python desktop_app.py
    python launcher.py
导出预览图：
    python desktop_app.py --preview [输出目录]
"""

from __future__ import annotations

import os
import shutil
import math
import sys
import tempfile
import uuid

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

import config
from core import evaluate, evaluate_heuristic, parse_text_input, parse_upload
from model_store import ModelConfigError, ModelStore

PRIMARY = "#2563EB"
PRIMARY_DARK = "#1D4ED8"
TEXT = "#0F172A"
MUTED = "#64748B"
ICON_IDLE = "#64748B"

DIMENSIONS = [(d["name"], int(round(d["weight"] * 100))) for d in config.DIMENSIONS]
UPLOAD_DIR = config.UPLOAD_FOLDER
MASKED_KEY = "••••••••••••"


# ---------------------------------------------------------------------------
# 图标与绘制工具（全部用 QPainter 现画，不依赖图片资源）
# ---------------------------------------------------------------------------
def draw_icon(painter: QPainter, kind: str, rect: QRectF, color: str) -> None:
    """在 rect 内按 24x24 网格绘制线性图标。"""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.topLeft())
    scale = min(rect.width(), rect.height()) / 24.0
    painter.scale(scale, scale)

    pen = QPen(QColor(color))
    pen.setWidthF(1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "text":
        painter.drawRoundedRect(QRectF(5, 3, 14, 18), 2.5, 2.5)
        painter.drawLine(QPointF(8.5, 8), QPointF(15.5, 8))
        painter.drawLine(QPointF(8.5, 12), QPointF(15.5, 12))
        painter.drawLine(QPointF(8.5, 16), QPointF(13, 16))
    elif kind == "upload":
        painter.drawLine(QPointF(12, 15), QPointF(12, 4))
        painter.drawPolyline(QPolygonF([QPointF(7.5, 8.5), QPointF(12, 4), QPointF(16.5, 8.5)]))
        painter.drawPolyline(
            QPolygonF([QPointF(4.5, 15), QPointF(4.5, 19.5), QPointF(19.5, 19.5), QPointF(19.5, 15)])
        )
    elif kind == "file":
        path = QPainterPath()
        path.moveTo(6, 3)
        path.lineTo(13.5, 3)
        path.lineTo(18.5, 8)
        path.lineTo(18.5, 21)
        path.lineTo(6, 21)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawPolyline(QPolygonF([QPointF(13.5, 3), QPointF(13.5, 8), QPointF(18.5, 8)]))
        painter.drawLine(QPointF(9, 13), QPointF(15.5, 13))
        painter.drawLine(QPointF(9, 16.5), QPointF(14, 16.5))
    elif kind == "gear":
        painter.setPen(QPen(QColor(color), 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawEllipse(QPointF(12, 12), 4.1, 4.1)
        pen2 = QPen(QColor(color))
        pen2.setWidthF(2.6)
        pen2.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen2)
        for i in range(8):
            angle = math.radians(i * 45)
            painter.drawLine(
                QPointF(12 + 6.6 * math.cos(angle), 12 + 6.6 * math.sin(angle)),
                QPointF(12 + 9.1 * math.cos(angle), 12 + 9.1 * math.sin(angle)),
            )
    elif kind == "trash":
        painter.drawLine(QPointF(4.5, 7), QPointF(19.5, 7))
        painter.drawPolyline(QPolygonF([QPointF(9, 7), QPointF(9, 4.5), QPointF(15, 4.5), QPointF(15, 7)]))
        painter.drawPolyline(
            QPolygonF([QPointF(6.5, 7), QPointF(7.5, 20), QPointF(16.5, 20), QPointF(17.5, 7)])
        )
        painter.drawLine(QPointF(10.3, 11), QPointF(10.3, 16.5))
        painter.drawLine(QPointF(13.7, 11), QPointF(13.7, 16.5))
    elif kind == "plus":
        painter.drawLine(QPointF(12, 5), QPointF(12, 19))
        painter.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif kind == "arrow-left":
        painter.drawLine(QPointF(19, 12), QPointF(5, 12))
        painter.drawPolyline(QPolygonF([QPointF(11, 6), QPointF(5, 12), QPointF(11, 18)]))
    elif kind == "chevron":
        painter.drawPolyline(QPolygonF([QPointF(9, 5.5), QPointF(15.5, 12), QPointF(9, 18.5)]))
    elif kind == "chevron-down":
        painter.drawPolyline(QPolygonF([QPointF(5.5, 9), QPointF(12, 15.5), QPointF(18.5, 9)]))
    elif kind == "info":
        painter.drawEllipse(QPointF(12, 12), 9, 9)
        painter.drawLine(QPointF(12, 11), QPointF(12, 16.5))
        dot = QPen(QColor(color))
        dot.setWidthF(2.2)
        dot.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(dot)
        painter.drawPoint(QPointF(12, 7.6))

    painter.restore()


def make_pixmap(kind: str, color: str, size: int = 20) -> QPixmap:
    ratio = 2
    pm = QPixmap(size * ratio, size * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    draw_icon(painter, kind, QRectF(0, 0, size, size), color)
    painter.end()
    return pm


def make_icon(kind: str, color: str, size: int = 20) -> QIcon:
    return QIcon(make_pixmap(kind, color, size))


def add_shadow(widget: QWidget, blur: int = 30, dy: int = 8, alpha: int = 24) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(37, 99, 235, alpha))
    widget.setGraphicsEffect(effect)


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def save_upload_file(src_path: str, dest_dir: str | None = None) -> str:
    """把用户选择的文件复制到 uploads 目录，返回保存后的路径。

    - 仅允许 txt / docx / pdf，超出 config.MAX_CONTENT_LENGTH 拒绝；
    - 同名文件自动追加序号，避免覆盖历史文件；
    - 上传目录由 dest_dir 指定（默认 config.UPLOAD_FOLDER）。
    """
    if not src_path or not os.path.isfile(src_path):
        raise ValueError("所选文件不存在或无法读取。")
    filename = os.path.basename(src_path)
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext not in config.ALLOWED_EXTENSIONS:
        raise ValueError("仅支持 .txt / .docx / .pdf 格式文件。")
    if os.path.getsize(src_path) > config.MAX_CONTENT_LENGTH:
        raise ValueError(f"文件超过 {format_size(config.MAX_CONTENT_LENGTH)} 限制。")

    target_dir = dest_dir or config.UPLOAD_FOLDER
    os.makedirs(target_dir, exist_ok=True)
    stem = os.path.splitext(filename)[0]
    dest = os.path.join(target_dir, filename)
    index = 1
    while os.path.exists(dest):
        dest = os.path.join(target_dir, f"{stem}_{index}{os.path.splitext(filename)[1]}")
        index += 1
    shutil.copy2(src_path, dest)
    return dest


# ---------------------------------------------------------------------------
# 自绘控件
# ---------------------------------------------------------------------------
class LogoWidget(QWidget):
    """品牌图标：蓝色圆角方块 + 白色文档线条。"""

    def __init__(self, size: int = 38, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, QColor("#3B82F6"))
        gradient.setColorAt(1.0, QColor("#1D4ED8"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(rect, 11, 11)

        pen = QPen(QColor("#FFFFFF"))
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        s = self.width() / 38.0
        painter.drawRoundedRect(QRectF(11 * s, 7 * s, 16 * s, 23 * s), 3.2 * s, 3.2 * s)
        painter.drawLine(QPointF(15 * s, 14 * s), QPointF(23 * s, 14 * s))
        painter.drawLine(QPointF(15 * s, 19 * s), QPointF(23 * s, 19 * s))
        painter.drawPolyline(
            QPolygonF([QPointF(15 * s, 24.5 * s), QPointF(18.4 * s, 27.2 * s), QPointF(23.6 * s, 22.2 * s)])
        )


class ModeSwitch(QWidget):
    """左上角输入方式切换：文本输入 / 上传文件。"""

    modeChanged = Signal(int)
    ITEMS = (("text", "文本输入"), ("upload", "上传文件"))

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._mode = 0
        self._hover = -1
        self.setFixedHeight(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

    def mode(self) -> int:
        return self._mode

    def set_mode(self, index: int, emit: bool = False) -> None:
        if index == self._mode:
            return
        self._mode = index
        self.update()
        if emit:
            self.modeChanged.emit(index)

    def _index_at(self, y: float) -> int:
        pad = 4.0
        row_h = (self.height() - 2 * pad) / 2.0
        return 0 if y < pad + row_h else 1

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hover = self._index_at(event.position().y())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = -1
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_mode(self._index_at(event.position().y()), emit=True)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#EEF4FB"))
        painter.drawRoundedRect(QRectF(0, 0, w, h), 14, 14)

        pad = 4.0
        row_h = (h - 2 * pad) / 2.0
        for i, (kind, label) in enumerate(self.ITEMS):
            active = i == self._mode
            rect = QRectF(pad, pad + i * row_h, w - 2 * pad, row_h)
            if active:
                painter.setPen(QPen(QColor("#DCE8F8"), 1))
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawRoundedRect(rect, 10, 10)
            elif i == self._hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 120))
                painter.drawRoundedRect(rect, 10, 10)
            color = PRIMARY if active else ICON_IDLE
            draw_icon(painter, kind, QRectF(rect.x() + 13, rect.center().y() - 10, 20, 20), color)
            font = QFont("Microsoft YaHei UI")
            font.setPixelSize(14)
            font.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Medium)
            painter.setFont(font)
            painter.setPen(QColor(color))
            painter.drawText(
                QRectF(rect.x() + 43, rect.y(), rect.width() - 50, rect.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                label,
            )


class SettingsButton(QWidget):
    """左下角设置入口：齿轮图标 + 文案。"""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._hover = False
        self._active = False
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("设置：大模型与 API 接入")

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())
        if self._active:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#EAF2FF"))
            painter.drawRoundedRect(rect, 12, 12)
        elif self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#F1F6FD"))
            painter.drawRoundedRect(rect, 12, 12)
        highlighted = self._active or self._hover
        color = PRIMARY if highlighted else ICON_IDLE
        draw_icon(painter, "gear", QRectF(12, (self.height() - 20) / 2, 20, 20), color)
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(14)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(PRIMARY if highlighted else "#475569"))
        painter.drawText(
            QRectF(44, 0, self.width() - 70, self.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "设置",
        )
        draw_icon(
            painter,
            "chevron",
            QRectF(self.width() - 28, (self.height() - 14) / 2, 14, 14),
            PRIMARY if self._active else "#94A3B8",
        )


class StyledComboBox(QComboBox):
    """统一样式的下拉框：右侧自绘 chevron，避免依赖平台默认箭头。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        draw_icon(painter, "chevron-down", QRectF(self.width() - 32, (self.height() - 16) / 2, 16, 16), ICON_IDLE)


class DropZone(QFrame):
    """上传文件模式下的拖拽区（仅展示，不读取文件内容）。"""

    clicked = Signal()
    fileDropped = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(260)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(0)
        layout.addStretch(1)

        badge = QLabel()
        badge.setObjectName("uploadBadge")
        badge.setFixedSize(64, 64)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(make_pixmap("upload", PRIMARY, 28))
        badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(18)

        title = QLabel("拖拽文件到此处，或点击选择文件")
        title.setObjectName("dropTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)
        layout.addSpacing(8)

        sub = QLabel("支持 TXT / DOCX / PDF，单个文件不超过 10MB")
        sub.setObjectName("dropSub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(sub)
        layout.addSpacing(20)

        button = QPushButton("选择文件")
        button.setObjectName("outlineButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(self.clicked.emit)
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)

    def _set_drag(self, active: bool) -> None:
        self.setProperty("drag", "true" if active else "false")
        repolish(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._set_drag(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_drag(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_drag(False)
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.fileDropped.emit(url.toLocalFile())
                event.acceptProposedAction()
                return
        event.ignore()


# ---------------------------------------------------------------------------
# 页面
# ---------------------------------------------------------------------------
class TextPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        label = QLabel("文档正文")
        label.setObjectName("cardTitle")
        hint = QLabel("建议 300 字以上，便于获得稳定评分")
        hint.setObjectName("mutedLabel")
        top.addWidget(label)
        top.addStretch(1)
        top.addWidget(hint)
        layout.addLayout(top)
        layout.addSpacing(12)

        self.editor = QTextEdit()
        self.editor.setObjectName("textEditor")
        self.editor.setAcceptRichText(False)
        self.editor.setPlaceholderText(
            "在此粘贴或输入需要评估的文档内容…\n\n"
            "例如：项目背景、核心论点、分点论述、数据支撑与总结。"
        )
        palette = self.editor.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#9AA9BC"))
        self.editor.setPalette(palette)
        layout.addWidget(self.editor, 1)
        layout.addSpacing(10)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(2, 0, 2, 0)
        self.count_label = QLabel("0 字")
        self.count_label.setObjectName("mutedLabel")
        tip = QLabel("内容仅用于本次评估，不会写入评估记录")
        tip.setObjectName("mutedLabel")
        bottom.addWidget(self.count_label)
        bottom.addStretch(1)
        bottom.addWidget(tip)
        layout.addLayout(bottom)


class UploadPage(QWidget):
    fileChanged = Signal()
    uploadError = Signal(str)

    def __init__(self, parent: QWidget | None = None, upload_dir: str | None = None):
        super().__init__(parent)
        self.current_file: str | None = None
        self.source_file: str | None = None
        self.upload_dir = upload_dir or UPLOAD_DIR

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        label = QLabel("选择文档")
        label.setObjectName("cardTitle")
        hint = QLabel("单次评估一份文档")
        hint.setObjectName("mutedLabel")
        top.addWidget(label)
        top.addStretch(1)
        top.addWidget(hint)
        layout.addLayout(top)
        layout.addSpacing(12)

        self.drop_zone = DropZone()
        self.drop_zone.clicked.connect(self._choose_file)
        self.drop_zone.fileDropped.connect(self.set_file)
        layout.addWidget(self.drop_zone, 1)
        layout.addSpacing(12)

        self.file_row = QFrame()
        self.file_row.setObjectName("fileRow")
        self.file_row.setFixedHeight(64)
        row = QHBoxLayout(self.file_row)
        row.setContentsMargins(12, 10, 8, 10)
        row.setSpacing(12)

        badge = QLabel()
        badge.setObjectName("fileBadge")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(make_pixmap("file", PRIMARY, 20))
        row.addWidget(badge)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        self.file_name = QLabel("")
        self.file_name.setObjectName("fileName")
        self.file_meta = QLabel("")
        self.file_meta.setObjectName("fileMeta")
        info.addWidget(self.file_name)
        info.addWidget(self.file_meta)
        row.addLayout(info, 1)

        remove_btn = QToolButton()
        remove_btn.setObjectName("iconButton")
        remove_btn.setIcon(make_icon("trash", "#94A3B8", 18))
        remove_btn.setIconSize(QSize(18, 18))
        remove_btn.setFixedSize(34, 34)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setToolTip("移除文件")
        remove_btn.clicked.connect(self.clear_file)
        row.addWidget(remove_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.file_row.setVisible(False)
        layout.addWidget(self.file_row)

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择文档", "", "支持的文档 (*.txt *.docx *.pdf);;所有文件 (*.*)"
        )
        if path:
            self.set_file(path)

    def set_file(self, path: str) -> None:
        """选择/拖入文件后复制保存到 uploads 目录，仅记录保存后的路径。"""
        try:
            saved = save_upload_file(path, self.upload_dir)
        except Exception as exc:
            self.uploadError.emit(str(exc))
            return
        self._discard_saved_file()
        self.source_file = path
        self.current_file = saved
        name = os.path.basename(saved)
        ext = os.path.splitext(name)[1].lstrip(".").upper() or "文件"
        try:
            size_text = format_size(os.path.getsize(saved))
        except OSError:
            size_text = "未知大小"
        self.file_name.setText(name)
        self.file_meta.setText(f"{ext} 文档  ·  {size_text}  ·  已保存至 uploads/")
        self.file_row.setVisible(True)
        self.fileChanged.emit()

    def _discard_saved_file(self) -> None:
        if self.current_file:
            try:
                if os.path.isfile(self.current_file):
                    os.remove(self.current_file)
            except OSError:
                pass

    def clear_file(self) -> None:
        self._discard_saved_file()
        self.current_file = None
        self.source_file = None
        self.file_row.setVisible(False)
        self.fileChanged.emit()


# ---------------------------------------------------------------------------
# 设置页：自建模型 API 列表 + 默认模型选择（仅保存在本机，API Key 加密）
# ---------------------------------------------------------------------------
class ApiRow(QFrame):
    def __init__(
        self,
        entry_id: str,
        model: str,
        api_base: str,
        api_key: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("apiRow")
        self.setFixedHeight(60)
        self.entry_id = entry_id
        self.model = model
        self.api_base = api_base
        self._api_key = api_key
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 8, 8)
        row.setSpacing(10)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        title = QLabel(model)
        title.setObjectName("apiName")
        meta = QLabel(f"{api_base}  ·  {MASKED_KEY}")
        meta.setObjectName("apiMeta")
        meta.setToolTip(api_base)
        info.addWidget(title)
        info.addWidget(meta)
        row.addLayout(info, 1)

        status = QLabel("已接入")
        status.setObjectName("apiStatus")
        row.addWidget(status)

        self.delete_btn = QToolButton()
        self.delete_btn.setObjectName("iconButton")
        self.delete_btn.setIcon(make_icon("trash", "#94A3B8", 18))
        self.delete_btn.setFixedSize(34, 34)
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.setToolTip("移除该模型")
        row.addWidget(self.delete_btn)


class SettingsPage(QWidget):
    """内嵌设置页：用户自行添加模型 API，API Key 加密保存在本机。"""

    modelChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None, store: ModelStore | None = None):
        super().__init__(parent)
        self.setObjectName("settingsPage")
        self.store = store or ModelStore()
        self.api_rows: list[ApiRow] = []
        self._loading = True

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(20)

        # 左卡片：默认模型 + 已接入 API 列表
        left = QFrame()
        left.setObjectName("card")
        add_shadow(left)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(24, 22, 24, 22)
        ll.setSpacing(0)

        section = QLabel("默认评估模型")
        section.setObjectName("sectionTitle")
        ll.addWidget(section)
        ll.addSpacing(4)
        model_sub = QLabel("从下方已接入的模型中选择当前评估使用的模型；模型与 API 均由你自行添加。")
        model_sub.setObjectName("mutedLabel")
        model_sub.setWordWrap(True)
        ll.addWidget(model_sub)
        ll.addSpacing(10)
        self.model_combo = StyledComboBox()
        self.model_combo.setPlaceholderText("尚未接入模型")
        self.model_combo.setFixedHeight(42)
        self.model_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        ll.addWidget(self.model_combo)
        ll.addSpacing(20)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        ll.addWidget(divider)
        ll.addSpacing(18)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        api_title = QLabel("已接入模型 API")
        api_title.setObjectName("sectionTitle")
        self.api_count_label = QLabel()
        self.api_count_label.setObjectName("mutedLabel")
        header.addWidget(api_title)
        header.addWidget(self.api_count_label)
        header.addStretch(1)
        header_hint = QLabel("仅保存在本机")
        header_hint.setObjectName("mutedLabel")
        header.addWidget(header_hint)
        ll.addLayout(header)
        ll.addSpacing(10)

        scroll = QScrollArea()
        scroll.setObjectName("apiScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        container.setObjectName("apiListContainer")
        self.api_layout = QVBoxLayout(container)
        self.api_layout.setContentsMargins(0, 0, 4, 0)
        self.api_layout.setSpacing(8)
        self.api_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.api_scroll = scroll
        scroll.setWidget(container)
        ll.addWidget(scroll, 1)
        ll.addSpacing(12)

        footer_hint = QLabel("配置仅保存在本机，API Key 经系统加密后写入本地配置文件，界面只显示掩码。")
        footer_hint.setObjectName("mutedLabel")
        footer_hint.setWordWrap(True)
        ll.addWidget(footer_hint)
        root.addWidget(left, 1)

        # 右列：添加入口 + 说明
        right_wrap = QWidget()
        right_wrap.setFixedWidth(304)
        right = QVBoxLayout(right_wrap)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(18)

        form = QFrame()
        form.setObjectName("card")
        add_shadow(form)
        fl = QVBoxLayout(form)
        fl.setContentsMargins(20, 18, 20, 18)
        fl.setSpacing(0)

        form_title = QLabel("添加模型 API")
        form_title.setObjectName("cardTitle")
        fl.addWidget(form_title)
        fl.addSpacing(4)
        form_sub = QLabel("模型名称、API 地址与 Key 均由你自行填写，接入后加密保存在本机。")
        form_sub.setObjectName("mutedLabel")
        form_sub.setWordWrap(True)
        fl.addWidget(form_sub)
        fl.addSpacing(14)

        model_label = QLabel("模型名称")
        model_label.setObjectName("fieldLabel")
        fl.addWidget(model_label)
        fl.addSpacing(6)
        self.model_edit = QLineEdit()
        self.model_edit.setFixedHeight(38)
        fl.addWidget(self.model_edit)
        fl.addSpacing(12)

        base_label = QLabel("API 地址")
        base_label.setObjectName("fieldLabel")
        fl.addWidget(base_label)
        fl.addSpacing(6)
        self.base_edit = QLineEdit()
        self.base_edit.setFixedHeight(38)
        fl.addWidget(self.base_edit)
        fl.addSpacing(12)

        key_label = QLabel("API Key")
        key_label.setObjectName("fieldLabel")
        fl.addWidget(key_label)
        fl.addSpacing(6)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("YOUR_API_KEY")
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setFixedHeight(38)
        fl.addWidget(self.key_edit)
        fl.addSpacing(10)

        self.form_hint = QLabel("配置仅保存在本机")
        self.form_hint.setObjectName("formHint")
        self.form_hint.setWordWrap(True)
        self.form_hint.setMinimumHeight(18)
        fl.addWidget(self.form_hint)
        fl.addSpacing(10)

        self.add_btn = QPushButton("接入 API")
        self.add_btn.setObjectName("primaryButton")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(self._on_add_api)
        fl.addWidget(self.add_btn)
        right.addWidget(form)

        info_card = QFrame()
        info_card.setObjectName("card")
        add_shadow(info_card)
        il = QVBoxLayout(info_card)
        il.setContentsMargins(20, 16, 20, 16)
        il.setSpacing(8)
        info_top = QHBoxLayout()
        info_top.setContentsMargins(0, 0, 0, 0)
        info_top.setSpacing(8)
        info_icon = QLabel()
        info_icon.setPixmap(make_pixmap("info", PRIMARY, 18))
        info_icon.setFixedSize(18, 18)
        info_title = QLabel("关于设置")
        info_title.setObjectName("cardTitle")
        info_top.addWidget(info_icon)
        info_top.addWidget(info_title)
        info_top.addStretch(1)
        il.addLayout(info_top)
        info_text = QLabel(
            "模型、API 地址与 API Key 只保存在本机配置文件，API Key 经 Windows 系统加密；"
            "界面只显示掩码，不写入日志。评估时文档内容会发送至你添加的 API 地址。"
        )
        info_text.setObjectName("tipText")
        info_text.setWordWrap(True)
        il.addWidget(info_text)
        info_chip = QLabel("当前：设置")
        info_chip.setObjectName("miniChip")
        info_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        il.addWidget(info_chip, 0, Qt.AlignmentFlag.AlignLeft)
        right.addWidget(info_card)
        right.addStretch(1)
        root.addWidget(right_wrap)

        self.empty_label = QLabel("暂未接入模型，可在右侧添加")
        self.empty_label.setObjectName("mutedLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._load_from_store()
        self._loading = False

    # -- 本地模型配置读写（API Key 经 DPAPI 加密保存在本机） -----------------
    def _load_from_store(self) -> None:
        entries, selected_id = self.store.load()
        for entry in entries:
            self._append_api_row(
                entry["id"], entry["model"], entry["api_base"], entry["api_key"]
            )
        self._refresh_api_state()
        self._rebuild_model_combo(selected_id)

    def selected_entry(self) -> ApiRow | None:
        index = self.model_combo.currentIndex()
        if 0 <= index < len(self.api_rows):
            return self.api_rows[index]
        return None

    def current_model_label(self) -> str:
        row = self.selected_entry()
        return row.model if row else ""

    def _rebuild_model_combo(self, preferred_id: str | None = None) -> None:
        current = self.selected_entry()
        target_id = preferred_id or (current.entry_id if current else None)
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for row in self.api_rows:
            self.model_combo.addItem(row.model, row.entry_id)
        index = next((i for i, row in enumerate(self.api_rows) if row.entry_id == target_id), -1)
        if index == -1 and self.api_rows:
            index = len(self.api_rows) - 1
        self.model_combo.setCurrentIndex(index)
        self.model_combo.blockSignals(False)

    def _on_model_changed(self, index: int) -> None:
        if self._loading:
            return
        self._persist()
        self._emit_model()

    def _emit_model(self) -> None:
        self.modelChanged.emit(self.current_model_label())

    def _persist(self) -> bool:
        entries = [
            {
                "id": row.entry_id,
                "model": row.model,
                "api_base": row.api_base,
                "api_key": row._api_key,
            }
            for row in self.api_rows
        ]
        row = self.selected_entry()
        try:
            self.store.save(entries, row.entry_id if row else None)
            return True
        except (ModelConfigError, OSError) as exc:
            self.form_hint.setText(f"本地保存失败：{exc}")
            return False

    def get_llm_config(self) -> dict | None:
        """返回当前选中模型的 API 配置；尚未接入任何模型时返回 None。"""
        row = self.selected_entry()
        if row is None:
            return None
        return {
            "enabled": True,
            "label": row.model,
            "api_base": row.api_base,
            "api_key": row._api_key,
            "model": row.model,
            "timeout": config.LLM_CONFIG["timeout"],
            "temperature": config.LLM_CONFIG["temperature"],
        }

    def _append_api_row(
        self, entry_id: str, model: str, api_base: str, api_key: str
    ) -> ApiRow:
        row = ApiRow(entry_id, model, api_base, api_key)
        row.delete_btn.clicked.connect(lambda checked=False, r=row: self._remove_api_row(r))
        self.api_rows.append(row)
        empty_index = self.api_layout.indexOf(self.empty_label)
        if empty_index != -1:
            self.api_layout.insertWidget(empty_index, row)
        else:
            self.api_layout.addWidget(row)
        return row

    def _sync_after_change(self, preferred_id: str | None = None) -> None:
        self._rebuild_model_combo(preferred_id)
        self._refresh_api_state()
        self._persist()
        self._emit_model()

    def _remove_api_row(self, row: ApiRow) -> None:
        if row in self.api_rows:
            self.api_rows.remove(row)
            self.api_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._sync_after_change()
        self.form_hint.setText("已移除该模型")

    def _refresh_api_state(self) -> None:
        count = len(self.api_rows)
        self.api_count_label.setText(f"· {count} 个")
        if count == 0:
            if self.api_layout.indexOf(self.empty_label) == -1:
                self.api_layout.addWidget(self.empty_label)
            self.empty_label.setVisible(True)
        else:
            self.empty_label.setVisible(False)

    def _on_add_api(self) -> None:
        model = self.model_edit.text().strip()
        base = self.base_edit.text().strip()
        key = self.key_edit.text().strip()
        if not model or not base or not key:
            self.form_hint.setText("请填写模型名称、API 地址与 API Key")
            return
        entry_id = uuid.uuid4().hex[:12]
        row = self._append_api_row(entry_id, model, base, key)
        self._sync_after_change(entry_id)
        self.model_edit.clear()
        self.base_edit.clear()
        self.key_edit.clear()
        if not self.form_hint.text().startswith("本地保存失败"):
            self.form_hint.setText(f"已接入「{model}」，已加密保存到本机")
        self.api_scroll.ensureWidgetVisible(row)


# ---------------------------------------------------------------------------
# 评估线程与结果页
# ---------------------------------------------------------------------------
class EvaluationWorker(QThread):
    """后台执行 core.evaluate，避免 API 调用阻塞界面。"""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, doc, llm_config: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.doc = doc
        self.llm_config = llm_config

    def run(self) -> None:
        try:
            result = evaluate(self.doc, self.llm_config)
            self.succeeded.emit(result)
        except Exception as exc:  # 解析/网络等异常统一反馈到界面
            self.failed.emit(str(exc))


class ScoreRing(QWidget):
    """总分圆环。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.value = 0.0
        self.setFixedSize(158, 158)

    def set_value(self, value: float) -> None:
        self.value = max(0.0, min(100.0, float(value)))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(13, 13, self.width() - 26, self.height() - 26)

        bg_pen = QPen(QColor("#E8F0FB"), 11)
        bg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(bg_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(rect, 90 * 16, -360 * 16)

        fg_pen = QPen(QColor(PRIMARY), 11)
        fg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(fg_pen)
        painter.drawArc(rect, 90 * 16, int(-360 * 16 * self.value / 100.0))

        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(34)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(TEXT))
        painter.drawText(
            QRectF(0, 38, self.width(), 52),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            f"{self.value:.1f}",
        )
        font2 = QFont("Microsoft YaHei UI")
        font2.setPixelSize(11)
        painter.setFont(font2)
        painter.setPen(QColor("#7B8CA3"))
        painter.drawText(
            QRectF(0, 92, self.width(), 22),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            "总分 / 100",
        )


class ResultPage(QWidget):
    """实际评估结果页面：总分、等级、维度卡片、证据与建议。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("resultPage")
        self.result = None
        self.score_ring: ScoreRing | None = None
        self.engine_label: QLabel | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("resultScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll)

    def set_result(self, result, model_label: str = "") -> None:
        self.result = result
        content = QWidget()
        content.setObjectName("resultContent")
        outer = QVBoxLayout(content)
        outer.setContentsMargins(0, 0, 6, 0)
        outer.setSpacing(14)

        # --- 总览卡片 ---
        summary = QFrame()
        summary.setObjectName("card")
        add_shadow(summary)
        sl = QHBoxLayout(summary)
        sl.setContentsMargins(24, 20, 24, 20)
        sl.setSpacing(22)

        self.score_ring = ScoreRing()
        self.score_ring.set_value(result.total_score)
        sl.addWidget(self.score_ring, 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(7)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        grade = QLabel(result.grade)
        grade.setObjectName("gradePill")
        grade.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(grade)
        if "fallback" in result.engine:
            engine_text = "引擎：调用失败，已回退内置引擎"
        elif result.engine.startswith("llm"):
            engine_text = f"引擎：{model_label or '大模型'}"
        else:
            engine_text = "引擎：内置启发式引擎"
        self.engine_label = QLabel(engine_text)
        self.engine_label.setObjectName("engineChip")
        self.engine_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.engine_label)
        top.addStretch(1)
        info.addLayout(top)

        comment = QLabel(result.overall_comment)
        comment.setObjectName("resultComment")
        comment.setWordWrap(True)
        info.addWidget(comment)

        doc = result.document
        meta = QLabel(
            f"{doc.filename}  ·  {doc.nonspace_count} 字  ·  {doc.paragraph_count} 段  ·  {doc.parse_message}"
        )
        meta.setObjectName("mutedLabel")
        meta.setWordWrap(True)
        info.addWidget(meta)

        if result.strengths:
            s_label = QLabel("优势维度：" + "、".join(result.strengths))
            s_label.setObjectName("mutedLabel")
            s_label.setWordWrap(True)
            info.addWidget(s_label)
        if result.weaknesses:
            w_label = QLabel("待改进维度：" + "、".join(result.weaknesses))
            w_label.setObjectName("mutedLabel")
            w_label.setWordWrap(True)
            info.addWidget(w_label)
        sl.addLayout(info, 1)
        outer.addWidget(summary)

        # --- 维度评分网格 ---
        heading = QLabel("维度评分")
        heading.setObjectName("cardTitle")
        outer.addWidget(heading)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for index, dim in enumerate(result.dimensions):
            grid.addWidget(self._build_dimension_card(dim), index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        outer.addLayout(grid)

        # --- 改进建议 ---
        suggestions_card = QFrame()
        suggestions_card.setObjectName("card")
        sug_layout = QVBoxLayout(suggestions_card)
        sug_layout.setContentsMargins(22, 18, 22, 18)
        sug_layout.setSpacing(8)
        sug_title = QLabel("改进建议")
        sug_title.setObjectName("cardTitle")
        sug_layout.addWidget(sug_title)
        if result.suggestions:
            for i, item in enumerate(result.suggestions, 1):
                item_label = QLabel(f"{i}. {item}")
                item_label.setObjectName("tipText")
                item_label.setWordWrap(True)
                sug_layout.addWidget(item_label)
        else:
            empty = QLabel("暂无改进建议。")
            empty.setObjectName("tipText")
            sug_layout.addWidget(empty)
        outer.addWidget(suggestions_card)
        outer.addStretch(1)

        self.scroll.setWidget(content)

    @staticmethod
    def _build_dimension_card(dim) -> QFrame:
        card = QFrame()
        card.setObjectName("dimResultCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        name = QLabel(dim.name)
        name.setObjectName("dimName")
        top.addWidget(name)
        weight = QLabel(f"权重 {int(round(dim.weight * 100))}%")
        weight.setObjectName("weightChip")
        weight.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(weight)
        top.addStretch(1)
        score = QLabel(f"{dim.score:.1f}")
        score.setObjectName("dimScore")
        unit = QLabel("/ 10")
        unit.setObjectName("dimScoreUnit")
        top.addWidget(score)
        top.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(top)

        bar = QProgressBar()
        bar.setObjectName("dimBar")
        bar.setRange(0, 100)
        bar.setValue(int(round(dim.score * 10)))
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        layout.addWidget(bar)

        comment = QLabel(dim.comment)
        comment.setObjectName("tipText")
        comment.setWordWrap(True)
        layout.addWidget(comment)

        if dim.evidence:
            evidence_text = "  ·  ".join(f"{k}：{v}" for k, v in dim.evidence.items())
            evidence = QLabel(evidence_text)
            evidence.setObjectName("evidenceLabel")
            evidence.setWordWrap(True)
            layout.addWidget(evidence)
        return card


# ---------------------------------------------------------------------------
# 自定义标题栏（无边框窗口：蓝底 + 最小化 / 关闭，无最大化）
# ---------------------------------------------------------------------------
class WindowButton(QWidget):
    """标题栏控制按钮：最小化 / 关闭。"""

    clicked = Signal()

    def __init__(self, kind: str, tooltip: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = kind
        self._hover = False
        self.setFixedSize(46, 42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._hover:
            if self.kind == "close":
                painter.fillRect(self.rect(), QColor("#E5484D"))
            else:
                painter.fillRect(self.rect(), QColor(255, 255, 255, 40))
        pen = QPen(QColor("#FFFFFF"))
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self.kind == "minimize":
            painter.drawLine(QPointF(cx - 6, cy), QPointF(cx + 6, cy))
        else:
            painter.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 5, cy + 5))
            painter.drawLine(QPointF(cx + 5, cy - 5), QPointF(cx - 5, cy + 5))


class TitleBar(QWidget):
    """自绘蓝色标题栏：可拖动窗口，右侧仅保留最小化与关闭。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(42)
        self._drag_offset = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 0, 0)
        layout.setSpacing(8)

        icon = QLabel()
        icon.setFixedSize(16, 16)
        icon.setPixmap(make_pixmap("text", "#FFFFFF", 16))
        layout.addWidget(icon)

        self.title_label = QLabel("文档评估系统")
        self.title_label.setObjectName("titleBarTitle")
        layout.addWidget(self.title_label)

        chip = QLabel("桌面版")
        chip.setObjectName("titleBarChip")
        chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(chip)
        layout.addStretch(1)

        self.min_btn = WindowButton("minimize", "最小化")
        self.close_btn = WindowButton("close", "关闭")
        layout.addWidget(self.min_btn)
        layout.addWidget(self.close_btn)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            self._drag_offset = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------
class MainWindow(QMainWindow):
    MODE_INFO = [
        (
            "文本输入",
            "粘贴或输入待评估的文档内容，系统将从六个维度评估文档质量",
        ),
        (
            "上传文件",
            "上传本地文档，支持 TXT、DOCX、PDF 格式，文件会保存到 uploads 目录后评估",
        ),
    ]

    def __init__(self, upload_dir: str | None = None, config_path: str | None = None) -> None:
        super().__init__()
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("文档评估系统")
        self.resize(1180, 800)
        self.setMinimumSize(1020, 720)
        self._mode = 0
        self._view = "workspace"
        self._upload_dir = upload_dir
        self._worker: EvaluationWorker | None = None
        self._pending_model_label = ""
        self.model_store = ModelStore(config_path)

        root = QWidget()
        root.setObjectName("rootWidget")
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.title_bar = TitleBar()
        self.title_bar.min_btn.clicked.connect(self.showMinimized)
        self.title_bar.close_btn.clicked.connect(self.close)
        root_layout.addWidget(self.title_bar)

        content = QWidget()
        content.setObjectName("contentArea")
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self._build_sidebar())
        content_layout.addWidget(self._build_main(), 1)
        root_layout.addWidget(content, 1)

        self.text_page.editor.textChanged.connect(self._on_text_changed)
        self.upload_page.fileChanged.connect(self._on_file_changed)
        self.upload_page.uploadError.connect(self._on_upload_error)
        self.settings_page.modelChanged.connect(self._on_model_changed)
        self.set_mode(0)

    # -- 构建：侧边栏 -------------------------------------------------------
    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(236)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(22, 24, 22, 20)
        layout.setSpacing(0)

        brand = QHBoxLayout()
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(10)
        brand.addWidget(LogoWidget(38))
        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(1)
        brand_title = QLabel("文档评估")
        brand_title.setObjectName("brandTitle")
        brand_sub = QLabel("大模型文档质量评估系统")
        brand_sub.setObjectName("brandSub")
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_sub)
        brand.addLayout(brand_text, 1)
        brand.addStretch(0)
        layout.addLayout(brand)
        layout.addSpacing(30)

        section = QLabel("输入方式")
        section.setObjectName("sidebarSection")
        layout.addWidget(section)
        layout.addSpacing(10)

        self.mode_switch = ModeSwitch()
        self.mode_switch.modeChanged.connect(self.set_mode)
        layout.addWidget(self.mode_switch)
        layout.addStretch(1)

        self.settings_btn = SettingsButton()
        self.settings_btn.clicked.connect(self._on_settings_clicked)
        layout.addWidget(self.settings_btn)
        return sidebar

    # -- 构建：主区域 -------------------------------------------------------
    def _build_main(self) -> QWidget:
        main = QWidget()
        layout = QVBoxLayout(main)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(4)
        self.title_label = QLabel("文本输入")
        self.title_label.setObjectName("pageTitle")
        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("pageSubtitle")
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.subtitle_label)
        header.addLayout(title_box)
        header.addStretch(1)
        self.badge = QLabel("当前模型：未接入")
        self.badge.setObjectName("badge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.back_btn = QPushButton("返回评估")
        self.back_btn.setObjectName("outlineButton")
        self.back_btn.setIcon(make_icon("arrow-left", PRIMARY, 16))
        self.back_btn.setIconSize(QSize(16, 16))
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self.show_workspace)
        self.back_btn.setVisible(False)
        header.addWidget(self.back_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        layout.addSpacing(22)

        self.body_stack = QStackedWidget()

        # --- 评估工作区：主卡片 + 右侧信息栏 ---
        workspace = QWidget()
        workspace.setObjectName("workspacePage")
        body = QHBoxLayout(workspace)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(20)

        # 主卡片
        card = QFrame()
        card.setObjectName("card")
        add_shadow(card)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(16)

        self.stack = QStackedWidget()
        self.text_page = TextPage()
        self.upload_page = UploadPage(upload_dir=self._upload_dir)
        self.stack.addWidget(self.text_page)
        self.stack.addWidget(self.upload_page)
        card_layout.addWidget(self.stack, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(12)
        self.status_label = QLabel("等待输入文本")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setProperty("state", "idle")
        footer.addWidget(self.status_label)
        footer.addStretch(1)
        self.evaluate_btn = QPushButton("开始评估")
        self.evaluate_btn.setObjectName("primaryButton")
        self.evaluate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.evaluate_btn.clicked.connect(self._on_evaluate)
        footer.addWidget(self.evaluate_btn)
        card_layout.addLayout(footer)
        body.addWidget(card, 1)

        # 右侧信息栏
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(18)
        right.addWidget(self._build_dimension_card())
        right.addWidget(self._build_tip_card())
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(304)
        body.addWidget(right_wrap)
        self.body_stack.addWidget(workspace)

        # --- 内嵌设置页与评估结果页（同一窗口内切换，不弹窗）---
        self.settings_page = SettingsPage(store=self.model_store)
        self.body_stack.addWidget(self.settings_page)
        self.result_page = ResultPage()
        self.body_stack.addWidget(self.result_page)
        layout.addWidget(self.body_stack, 1)
        return main

    def _build_dimension_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        add_shadow(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        title = QLabel("评估维度")
        title.setObjectName("cardTitle")
        unit = QLabel("满分 100")
        unit.setObjectName("mutedLabel")
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(unit)
        layout.addLayout(top)
        layout.addSpacing(4)
        sub = QLabel("六个维度加权汇总，权重之和为 100%")
        sub.setObjectName("mutedLabel")
        layout.addWidget(sub)
        layout.addSpacing(16)

        for index, (name, weight) in enumerate(DIMENSIONS):
            row = QVBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            name_label = QLabel(name)
            name_label.setObjectName("dimName")
            weight_label = QLabel(f"{weight}%")
            weight_label.setObjectName("dimWeight")
            line.addWidget(name_label)
            line.addStretch(1)
            line.addWidget(weight_label)
            row.addLayout(line)
            bar = QProgressBar()
            bar.setObjectName("dimBar")
            bar.setRange(0, 20)
            bar.setValue(weight)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            row.addWidget(bar)
            layout.addLayout(row)
            if index != len(DIMENSIONS) - 1:
                layout.addSpacing(12)
        return card

    def _build_tip_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        add_shadow(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(make_pixmap("info", PRIMARY, 18))
        icon.setFixedSize(18, 18)
        title = QLabel("操作提示")
        title.setObjectName("cardTitle")
        top.addWidget(icon)
        top.addWidget(title)
        top.addStretch(1)
        layout.addLayout(top)

        self.tip_label = QLabel("")
        self.tip_label.setObjectName("tipText")
        self.tip_label.setWordWrap(True)
        layout.addWidget(self.tip_label)
        layout.addSpacing(2)

        self.tip_chip = QLabel("当前：文本输入")
        self.tip_chip.setObjectName("miniChip")
        self.tip_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.tip_chip, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    # -- 交互逻辑 -------------------------------------------------------------
    def set_mode(self, index: int) -> None:
        index = 0 if index not in (0, 1) else index
        self._mode = index
        self.mode_switch.set_mode(index)
        self.stack.setCurrentIndex(index)
        if index == 0:
            self.tip_label.setText(
                "点击「开始评估」后，系统会从六个维度给出评分与改进建议。\n\n"
                "评估使用设置中选定的在线模型，需先接入对应 API Key。"
            )
            self.tip_chip.setText("当前：文本输入")
            self._on_text_changed()
        else:
            self.tip_label.setText(
                "支持 TXT、DOCX、PDF 三种格式，单个文件不超过 10MB。\n\n"
                "选择的文件会复制保存到 uploads 目录，可随时移除并重新选择。"
            )
            self.tip_chip.setText("当前：上传文件")
            self._on_file_changed()
        self.show_workspace()

    def _set_status(self, text: str, state: str = "idle") -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("state", state)
        repolish(self.status_label)

    def _on_text_changed(self) -> None:
        if self._mode != 0:
            return
        text = self.text_page.editor.toPlainText().strip()
        count = len(text)
        self.text_page.count_label.setText(f"{count} 字")
        if count:
            self._set_status(f"已输入 {count} 字，等待评估", "idle")
        else:
            self._set_status("等待输入文本", "idle")

    def _on_file_changed(self) -> None:
        if self._mode != 1:
            return
        path = self.upload_page.current_file
        if path:
            self._set_status(f"已保存至 uploads/{os.path.basename(path)}，等待评估", "idle")
        else:
            self._set_status("等待选择文件", "idle")

    def _on_upload_error(self, message: str) -> None:
        self._set_status(f"上传失败：{message}", "warn")

    def _on_model_changed(self, label: str) -> None:
        if self._view == "workspace":
            self.badge.setText(f"当前模型：{label}" if label else "当前模型：未接入")

    def _prepare_document(self):
        """根据当前模式构建 DocumentInfo；校验失败时提示并返回 None。"""
        if self._mode == 0:
            text = self.text_page.editor.toPlainText().strip()
            if not text:
                self._set_status("请先输入需要评估的文档内容", "warn")
                return None
            try:
                return parse_text_input(text)
            except ValueError as exc:
                self._set_status(str(exc), "warn")
                return None
        path = self.upload_page.current_file
        if not path:
            self._set_status("请先选择需要评估的文档", "warn")
            return None
        try:
            with open(path, "rb") as handle:
                raw = handle.read()
            return parse_upload(os.path.basename(path), raw)
        except Exception as exc:
            self._set_status(f"文件解析失败：{exc}", "warn")
            return None

    def _on_evaluate(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        doc = self._prepare_document()
        if doc is None:
            return
        llm_config = self.settings_page.get_llm_config()
        if llm_config is None:
            self._set_status("请先在设置中添加模型 API 后再开始评估", "warn")
            return

        self._pending_model_label = llm_config["label"]
        self.evaluate_btn.setEnabled(False)
        self.evaluate_btn.setText("评估中…")
        self._set_status(f"正在调用 {llm_config['label']} 评估，请稍候…", "info")
        self._worker = EvaluationWorker(doc, llm_config, self)
        self._worker.succeeded.connect(self._on_eval_succeeded)
        self._worker.failed.connect(self._on_eval_failed)
        self._worker.start()

    def _restore_evaluate_button(self) -> None:
        self.evaluate_btn.setEnabled(True)
        self.evaluate_btn.setText("开始评估")

    def _on_eval_succeeded(self, result) -> None:
        self._restore_evaluate_button()
        self.result_page.set_result(result, self._pending_model_label)
        self._view = "result"
        self.body_stack.setCurrentIndex(2)
        self.settings_btn.set_active(False)
        self.badge.setVisible(True)
        self.back_btn.setVisible(True)
        self.back_btn.setText("返回修改")
        self.title_label.setText("评估报告")
        self.subtitle_label.setText(
            f"{result.document.filename}  ·  总分 {result.total_score:.1f} 分  ·  {result.grade}"
        )
        if result.engine.startswith("llm"):
            self.badge.setText(f"引擎：{self._pending_model_label}")
        elif "fallback" in result.engine:
            self.badge.setText("引擎：已回退内置引擎")
        else:
            self.badge.setText("引擎：内置启发式引擎")

    def _on_eval_failed(self, message: str) -> None:
        self._restore_evaluate_button()
        self._set_status(f"评估失败：{message}", "warn")

    def _on_settings_clicked(self) -> None:
        if self._view == "settings":
            self.show_workspace()
        else:
            self.open_settings()

    def show_workspace(self) -> None:
        self._view = "workspace"
        self.body_stack.setCurrentIndex(0)
        self.settings_btn.set_active(False)
        self.badge.setVisible(True)
        model_label = self.settings_page.current_model_label()
        self.badge.setText(f"当前模型：{model_label}" if model_label else "当前模型：未接入")
        self.back_btn.setVisible(False)
        title, subtitle = self.MODE_INFO[self._mode]
        self.title_label.setText(title)
        self.subtitle_label.setText(subtitle)

    def open_settings(self) -> SettingsPage:
        self._view = "settings"
        self.body_stack.setCurrentIndex(1)
        self.settings_btn.set_active(True)
        self.badge.setVisible(False)
        self.back_btn.setVisible(True)
        self.back_btn.setText("返回评估")
        self.title_label.setText("设置")
        self.subtitle_label.setText("自行添加模型 API，配置仅保存在本机，API Key 加密存储")
        return self.settings_page


# ---------------------------------------------------------------------------
# 样式表
# ---------------------------------------------------------------------------
def build_stylesheet() -> str:
    return f"""
    QWidget {{
        color: {TEXT};
        font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC";
        font-size: 13px;
    }}
    QWidget#rootWidget {{ background: #F3F7FD; }}
    QWidget#titleBar {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2F6FED, stop:1 #2563EB);
    }}
    QLabel#titleBarTitle {{ color: #FFFFFF; font-size: 13px; font-weight: 600; }}
    QLabel#titleBarChip {{
        color: #FFFFFF;
        background: #4C85F1;
        border-radius: 9px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QWidget#contentArea {{ background: transparent; }}
    QFrame#sidebar {{
        background: #FFFFFF;
        border-right: 1px solid #E4ECF7;
    }}
    QLabel#brandTitle {{ font-size: 17px; font-weight: 700; color: {TEXT}; }}
    QLabel#brandSub {{ font-size: 10px; color: #8A9AB0; }}
    QLabel#sidebarSection {{ font-size: 11px; font-weight: 600; color: #8A9AB0; }}
    QLabel#pageTitle {{ font-size: 24px; font-weight: 700; color: {TEXT}; }}
    QLabel#pageSubtitle {{ font-size: 13px; color: #6B7C93; }}
    QLabel#badge {{
        background: #E8F1FF;
        color: {PRIMARY};
        border-radius: 13px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 600;
    }}
    QFrame#card {{
        background: #FFFFFF;
        border: 1px solid #E2EBF7;
        border-radius: 16px;
    }}
    QWidget#workspacePage, QWidget#settingsPage {{ background: transparent; }}
    QFrame#divider {{ background: #EDF3FB; border: none; }}
    QLabel#cardTitle {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
    QLabel#mutedLabel {{ font-size: 12px; color: #7B8CA3; }}
    QLabel#tipText {{ font-size: 13px; color: #475569; }}
    QLabel#miniChip {{
        background: #F1F6FD;
        color: {PRIMARY};
        border-radius: 11px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#dimName {{ font-size: 13px; color: #334155; }}
    QLabel#dimWeight {{ font-size: 12px; font-weight: 600; color: {PRIMARY}; }}
    QProgressBar#dimBar {{
        background: #EAF1FA;
        border: none;
        border-radius: 3px;
        min-height: 6px;
        max-height: 6px;
    }}
    QProgressBar#dimBar::chunk {{
        background: #4C8DF6;
        border-radius: 3px;
    }}
    QTextEdit#textEditor {{
        background: #FBFDFF;
        border: 1px solid #DCE7F5;
        border-radius: 12px;
        padding: 14px;
        font-size: 14px;
        color: {TEXT};
        selection-background-color: #CFE0FF;
        selection-color: {TEXT};
    }}
    QTextEdit#textEditor:focus {{
        border: 1px solid #3B82F6;
        background: #FFFFFF;
    }}
    QFrame#dropZone {{
        background: #F8FBFF;
        border: 2px dashed #B9CFF1;
        border-radius: 16px;
    }}
    QFrame#dropZone:hover {{
        background: #F1F7FF;
        border-color: #7AA7EF;
    }}
    QFrame#dropZone[drag="true"] {{
        background: #EAF3FF;
        border: 2px solid {PRIMARY};
    }}
    QLabel#uploadBadge {{ background: #E8F1FF; border-radius: 32px; }}
    QLabel#dropTitle {{ font-size: 15px; font-weight: 600; color: #1E293B; }}
    QLabel#dropSub {{ font-size: 12px; color: #7B8CA3; }}
    QFrame#fileRow {{
        background: #F8FBFF;
        border: 1px solid #E0EBF9;
        border-radius: 12px;
    }}
    QLabel#fileBadge {{ background: #E8F1FF; border-radius: 10px; }}
    QLabel#fileName {{ font-size: 13px; font-weight: 600; color: #1E293B; }}
    QLabel#fileMeta {{ font-size: 12px; color: #7B8CA3; }}
    QToolButton#iconButton {{
        background: transparent;
        border: none;
        border-radius: 8px;
        padding: 4px;
    }}
    QToolButton#iconButton:hover {{ background: #FEECEC; }}
    QLabel#statusLabel {{
        color: #64748B;
        background: #F5F8FD;
        border-radius: 9px;
        padding: 7px 12px;
        font-size: 12px;
    }}
    QLabel#statusLabel[state="warn"] {{ color: #B45309; background: #FFF7E6; }}
    QLabel#statusLabel[state="info"] {{ color: {PRIMARY_DARK}; background: #EAF2FF; }}
    QPushButton#primaryButton {{
        background: {PRIMARY};
        color: #FFFFFF;
        border: none;
        border-radius: 10px;
        padding: 10px 26px;
        font-size: 14px;
        font-weight: 600;
    }}
    QPushButton#primaryButton:hover {{ background: {PRIMARY_DARK}; }}
    QPushButton#primaryButton:pressed {{ background: #1E40AF; }}
    QPushButton#outlineButton {{
        background: #FFFFFF;
        color: {PRIMARY};
        border: 1px solid #BFD5F5;
        border-radius: 10px;
        padding: 9px 20px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#outlineButton:hover {{ background: #F4F8FF; border-color: #8FB4F0; }}
    QPushButton#outlineButton:pressed {{ background: #EAF2FF; }}
    QPushButton#smallPrimary {{
        background: {PRIMARY};
        color: #FFFFFF;
        border: none;
        border-radius: 9px;
        padding: 8px 20px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#smallPrimary:hover {{ background: {PRIMARY_DARK}; }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: #D5E2F3;
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{ background: #B9CDEB; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
    QDialog#settingsDialog {{ background: #FFFFFF; }}
    QLabel#dialogTitle {{ font-size: 20px; font-weight: 700; color: {TEXT}; }}
    QLabel#sectionTitle {{ font-size: 13px; font-weight: 700; color: #1E293B; }}
    QLabel#fieldLabel {{ font-size: 12px; font-weight: 600; color: #64748B; }}
    QLabel#apiName {{ font-size: 13px; font-weight: 600; color: #1E293B; }}
    QLabel#apiMeta {{ font-size: 11px; color: #7B8CA3; }}
    QLabel#apiStatus {{
        background: #E8F1FF;
        color: {PRIMARY};
        border-radius: 10px;
        padding: 3px 9px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#formHint {{ font-size: 12px; color: #7B8CA3; }}
    QFrame#apiForm {{
        background: #F8FBFF;
        border: 1px solid #E0EBF9;
        border-radius: 14px;
    }}
    QFrame#apiRow {{
        background: #FFFFFF;
        border: 1px solid #E1ECFA;
        border-radius: 12px;
    }}
    QLineEdit {{
        background: #FFFFFF;
        border: 1px solid #D9E5F6;
        border-radius: 9px;
        padding: 8px 11px;
        font-size: 13px;
        color: {TEXT};
        selection-background-color: #CFE0FF;
    }}
    QLineEdit:focus {{ border: 1px solid {PRIMARY}; }}
    QComboBox {{
        background: #FBFDFF;
        border: 1px solid #D9E5F6;
        border-radius: 10px;
        padding: 8px 12px;
        font-size: 13px;
        color: {TEXT};
    }}
    QComboBox:hover {{ border-color: #9FC1F2; }}
    QComboBox:focus {{ border-color: {PRIMARY}; }}
    QComboBox::drop-down {{ border: none; width: 30px; }}
    QComboBox QAbstractItemView {{
        background: #FFFFFF;
        border: 1px solid #DCE7F5;
        padding: 4px;
        selection-background-color: #EAF2FF;
        selection-color: {PRIMARY_DARK};
        outline: 0;
    }}
    QScrollArea#apiScroll {{ background: transparent; border: none; }}
    QWidget#apiListContainer {{ background: transparent; }}
    QWidget#resultPage, QWidget#resultContent {{ background: transparent; }}
    QScrollArea#resultScroll {{ background: transparent; border: none; }}
    QFrame#dimResultCard {{
        background: #FFFFFF;
        border: 1px solid #E2EBF7;
        border-radius: 14px;
    }}
    QLabel#gradePill {{
        background: #E8F1FF;
        color: {PRIMARY_DARK};
        border-radius: 12px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 700;
    }}
    QLabel#engineChip {{
        background: #F1F6FD;
        color: {PRIMARY};
        border-radius: 10px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#resultComment {{ font-size: 14px; color: #334155; }}
    QLabel#dimScore {{ font-size: 22px; font-weight: 700; color: {PRIMARY}; }}
    QLabel#dimScoreUnit {{ font-size: 11px; color: #7B8CA3; }}
    QLabel#weightChip {{
        background: #F1F6FD;
        color: #64748B;
        border-radius: 9px;
        padding: 2px 8px;
        font-size: 11px;
    }}
    QLabel#evidenceLabel {{
        background: #F8FBFF;
        border: 1px solid #E6EFFA;
        border-radius: 9px;
        padding: 5px 9px;
        font-size: 11px;
        color: #6B7C93;
    }}
    """


def create_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("文档评估系统")
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet())
    return app


def export_previews(out_dir: str) -> list[str]:
    """导出界面预览图（文本 / 上传 / 设置 / 评估结果），便于评审与回归对比。"""
    app = create_app(sys.argv[:1])
    os.makedirs(out_dir, exist_ok=True)
    tmp_upload = tempfile.mkdtemp(prefix="doc_eval_preview_")
    window = MainWindow(
        upload_dir=tmp_upload,
        config_path=os.path.join(tmp_upload, "config.json"),
    )
    window.show()
    for _ in range(6):
        app.processEvents()

    outputs: list[str] = []

    def snap(widget: QWidget, filename: str) -> None:
        for _ in range(4):
            app.processEvents()
        path = os.path.abspath(os.path.join(out_dir, filename))
        widget.grab().save(path)
        outputs.append(path)

    try:
        snap(window, "01_text_mode.png")

        window.set_mode(1)
        sample = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample", "样本文档_良好.txt")
        if os.path.isfile(sample):
            window.upload_page.set_file(sample)
        snap(window, "02_upload_mode.png")

        window.set_mode(0)
        window.open_settings()
        snap(window, "03_settings.png")

        # 结果页预览用内置启发式引擎生成示例结果（不发起网络请求）
        with open(sample, "r", encoding="utf-8") as handle:
            demo_doc = parse_text_input(handle.read())
        demo_result = evaluate_heuristic(demo_doc)
        window._on_eval_succeeded(demo_result)
        snap(window, "04_result.png")

        window.show_workspace()
    finally:
        window.close()
        shutil.rmtree(tmp_upload, ignore_errors=True)
    return outputs


def main() -> int:
    args = sys.argv[1:]
    if "--preview" in args:
        idx = args.index("--preview")
        out_dir = args[idx + 1] if idx + 1 < len(args) and not args[idx + 1].startswith("-") else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "docs", "ui_preview"
        )
        for path in export_previews(out_dir):
            print(path)
        return 0

    app = create_app()
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
