# -*- coding: utf-8 -*-
"""
ui_sample.py
大模型生成文档评估系统 —— PySide6 桌面前端 UI 样板（PRD F-008）。

范围：
    - 只实现蓝白简约风界面与静态交互（模式切换、文本输入、选择文件、设置弹窗）；
    - 不接入 core 评估逻辑，不读取文件内容、不发起网络请求、不保存凭据；
    - 运行：python ui_sample.py
    - 导出预览图：python ui_sample.py --preview [输出目录]
"""

from __future__ import annotations

import math
import os
import sys

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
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

PRIMARY = "#2563EB"
PRIMARY_DARK = "#1D4ED8"
TEXT = "#0F172A"
MUTED = "#64748B"
ICON_IDLE = "#64748B"

DIMENSIONS = [
    ("内容完整性", 20),
    ("逻辑结构", 15),
    ("语言表达", 15),
    ("事实准确性", 15),
    ("原创性与深度", 20),
    ("格式规范", 15),
]

MODELS = [
    "GPT-4o mini",
    "DeepSeek Chat",
    "通义千问 Plus",
    "本地启发式引擎（不调用 API）",
]

SAMPLE_APIS = [
    ("OpenAI 默认", "https://api.openai.com/v1", "sk-••••••••••••7Q2a"),
    ("DeepSeek", "https://api.deepseek.com/v1", "sk-••••••••••••a91F"),
]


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
        tip = QLabel("仅界面演示，不读取真实评估结果")
        tip.setObjectName("mutedLabel")
        bottom.addWidget(self.count_label)
        bottom.addStretch(1)
        bottom.addWidget(tip)
        layout.addLayout(bottom)


class UploadPage(QWidget):
    fileChanged = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.current_file: str | None = None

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
        if not path or not os.path.isfile(path):
            return
        self.current_file = path
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lstrip(".").upper() or "文件"
        try:
            size_text = format_size(os.path.getsize(path))
        except OSError:
            size_text = "未知大小"
        self.file_name.setText(name)
        self.file_meta.setText(f"{ext} 文档  ·  {size_text}  ·  已就绪")
        self.file_row.setVisible(True)
        self.fileChanged.emit()

    def clear_file(self) -> None:
        self.current_file = None
        self.file_row.setVisible(False)
        self.fileChanged.emit()


# ---------------------------------------------------------------------------
# 设置弹窗（界面样板：模型选择 + API 接入/删除演示，不保存真实凭据）
# ---------------------------------------------------------------------------
class ApiRow(QFrame):
    def __init__(self, name: str, base: str, masked_key: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("apiRow")
        self.setFixedHeight(60)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 8, 8)
        row.setSpacing(10)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        title = QLabel(name)
        title.setObjectName("apiName")
        meta = QLabel(f"{base}  ·  {masked_key}")
        meta.setObjectName("apiMeta")
        meta.setToolTip(base)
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
        self.delete_btn.setToolTip("移除该 API")
        row.addWidget(self.delete_btn)


class SettingsPage(QWidget):
    """内嵌设置页：在当前窗口主区域直接显示，不弹出独立窗口。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("settingsPage")
        self.api_rows: list[ApiRow] = []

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
        model_sub = QLabel("选择点击「开始评估」时默认使用的引擎；本地引擎无需联网。")
        model_sub.setObjectName("mutedLabel")
        model_sub.setWordWrap(True)
        ll.addWidget(model_sub)
        ll.addSpacing(10)
        self.model_combo = StyledComboBox()
        self.model_combo.addItems(MODELS)
        self.model_combo.setFixedHeight(42)
        self.model_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        ll.addWidget(self.model_combo)
        ll.addSpacing(20)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        ll.addWidget(divider)
        ll.addSpacing(18)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        api_title = QLabel("已接入 API")
        api_title.setObjectName("sectionTitle")
        self.api_count_label = QLabel()
        self.api_count_label.setObjectName("mutedLabel")
        header.addWidget(api_title)
        header.addWidget(self.api_count_label)
        header.addStretch(1)
        header_hint = QLabel("仅内存演示")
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

        footer_hint = QLabel("新增与移除仅在当前界面内存中生效，不保存真实 API Key。")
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

        form_title = QLabel("添加 API 接入")
        form_title.setObjectName("cardTitle")
        fl.addWidget(form_title)
        fl.addSpacing(4)
        form_sub = QLabel("填写以下信息，将新接口加入左侧列表。")
        form_sub.setObjectName("mutedLabel")
        form_sub.setWordWrap(True)
        fl.addWidget(form_sub)
        fl.addSpacing(14)

        name_label = QLabel("名称")
        name_label.setObjectName("fieldLabel")
        fl.addWidget(name_label)
        fl.addSpacing(6)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：DeepSeek")
        self.name_edit.setFixedHeight(38)
        fl.addWidget(self.name_edit)
        fl.addSpacing(12)

        base_label = QLabel("API Base")
        base_label.setObjectName("fieldLabel")
        fl.addWidget(base_label)
        fl.addSpacing(6)
        self.base_edit = QLineEdit()
        self.base_edit.setPlaceholderText("https://api.example.com/v1")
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

        self.form_hint = QLabel("演示模式：不会发起真实请求")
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
            "所有改动仅用于界面预览：不会发起真实请求，也不会保存任何 API 凭据。"
            "点击左上角输入方式或右上角返回按钮可回到评估页面。"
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

        self.empty_label = QLabel("暂未接入 API，可在右侧添加")
        self.empty_label.setObjectName("mutedLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        for name, base, masked in SAMPLE_APIS:
            self._append_api_row(name, base, masked)
        self._refresh_api_state()

    # -- API 列表操作（仅内存 UI 演示） ------------------------------------
    def _append_api_row(self, name: str, base: str, masked: str) -> ApiRow:
        row = ApiRow(name, base, masked)
        row.delete_btn.clicked.connect(lambda checked=False, r=row: self._remove_api_row(r))
        self.api_rows.append(row)
        empty_index = self.api_layout.indexOf(self.empty_label)
        if empty_index != -1:
            self.api_layout.insertWidget(empty_index, row)
        else:
            self.api_layout.addWidget(row)
        return row

    def _insert_empty_label(self) -> None:
        if self.empty_label.parent() is not self.api_layout.parentWidget():
            self.api_layout.addWidget(self.empty_label)
        self.empty_label.setVisible(True)

    def _remove_api_row(self, row: ApiRow) -> None:
        if row in self.api_rows:
            self.api_rows.remove(row)
            self.api_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._refresh_api_state()
        self.form_hint.setText("已移除该 API（仅界面演示）")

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
        base = self.base_edit.text().strip()
        key = self.key_edit.text().strip()
        if not base or not key:
            self.form_hint.setText("请填写 API Base 与 API Key")
            return
        name = self.name_edit.text().strip() or "未命名 API"
        row = self._append_api_row(name, base, "••••••••••••")
        self._refresh_api_state()
        self.name_edit.clear()
        self.base_edit.clear()
        self.key_edit.clear()
        self.form_hint.setText(f"已添加「{name}」（仅界面演示）")
        self.api_scroll.ensureWidgetVisible(row)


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

        chip = QLabel("UI 样板")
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
            "上传本地文档，支持 TXT、DOCX、PDF 格式，文件仅在本地解析",
        ),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("文档评估系统 · UI 样板")
        self.resize(1180, 800)
        self.setMinimumSize(1020, 720)
        self._mode = 0
        self._view = "workspace"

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
        self.badge = QLabel("UI 样板 · 未接入评估功能")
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
        self.upload_page = UploadPage()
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

        # --- 内嵌设置页（同一窗口内切换，不弹窗）---
        self.settings_page = SettingsPage()
        self.body_stack.addWidget(self.settings_page)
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

    # -- 交互逻辑（仅界面状态） ---------------------------------------------
    def set_mode(self, index: int) -> None:
        index = 0 if index not in (0, 1) else index
        self._mode = index
        self.mode_switch.set_mode(index)
        self.stack.setCurrentIndex(index)
        if index == 0:
            self.tip_label.setText(
                "点击「开始评估」后，系统会从六个维度给出评分与改进建议。\n\n"
                "建议文档结构清晰、包含小标题与总结，便于获得更稳定的评分。"
            )
            self.tip_chip.setText("当前：文本输入")
            self._on_text_changed()
        else:
            self.tip_label.setText(
                "支持 TXT、DOCX、PDF 三种格式，单个文件不超过 10MB。\n\n"
                "选择文件后会显示在输入区下方，可随时移除并重新选择。"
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
            self._set_status(f"已选择：{os.path.basename(path)}", "idle")
        else:
            self._set_status("等待选择文件", "idle")

    def _on_evaluate(self) -> None:
        if self._mode == 0:
            text = self.text_page.editor.toPlainText().strip()
            if not text:
                self._set_status("请先输入需要评估的文档内容", "warn")
                return
            self._set_status(f"界面样板：已收到 {len(text)} 字，评估功能尚未接入（PRD F-008）", "info")
        else:
            path = self.upload_page.current_file
            if not path:
                self._set_status("请先选择需要评估的文档", "warn")
                return
            self._set_status(
                f"界面样板：已选择「{os.path.basename(path)}」，评估功能尚未接入（PRD F-008）", "info"
            )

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
        self.title_label.setText("设置")
        self.subtitle_label.setText("管理默认评估模型与 API 接入，所有改动仅用于界面演示")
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
    """


def create_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("文档评估系统 UI 样板")
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet())
    return app


def export_previews(out_dir: str) -> list[str]:
    """导出三张界面预览图，便于评审与回归对比。"""
    app = create_app(sys.argv[:1])
    os.makedirs(out_dir, exist_ok=True)
    window = MainWindow()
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

    snap(window, "01_text_mode.png")

    window.set_mode(1)
    sample = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample", "样本文档_良好.txt")
    if os.path.isfile(sample):
        window.upload_page.set_file(sample)
    snap(window, "02_upload_mode.png")

    window.set_mode(0)
    window.open_settings()
    snap(window, "03_settings.png")

    window.show_workspace()
    window.close()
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
