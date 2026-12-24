"""可复用的自定义控件和图像绘制工具。"""

from typing import TYPE_CHECKING, Any, Optional, Dict

from PySide6.QtCore import Qt, QPoint, QRect, QEvent
from PySide6.QtGui import QPixmap, QImage, QFont, QMouseEvent
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QPushButton, QFrame,
    QStyledItemDelegate, QStyle, QStyleOptionViewItem,
)

from .compat import Image, ImageDraw, ImageFont
from .config import (COLORS, get_colors, LOGO_SIZE, LOGO_BOX_SIZE,
                     LOGO_RADIUS, LOGO_FILE_NAME)

if TYPE_CHECKING:
    from .player import MusicPlayer

def _pil_to_pixmap(img: Any) -> QPixmap:
    rgba = img.convert("RGBA")
    data: bytes = rgba.tobytes("raw", "RGBA")
    q_img = QImage(data, rgba.width, rgba.height, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(q_img)


def _create_icon_pixmap(size: int = 64, style: str = "music_note",
                        icon_color: Optional[str] = None,
                        bg_color: Optional[str] = None) -> QPixmap:
    """3.4.37 样式：无底框、无描边，透明背景纯图标（修复封面边痕）"""
    ic = icon_color or COLORS["icon_main"]
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))  # 完全透明背景
    draw = ImageDraw.Draw(img)
    cx = cy = size // 2
    if style == "vinyl":
        r = size // 2.2
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#111111")
        for i in range(1, 4):
            rr = r - i * size // 10
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                         outline="#333333", width=max(1, size // 50))
        draw.ellipse([cx - size // 6, cy - size // 6,
                      cx + size // 6, cy + size // 6], fill=ic)
        draw.ellipse([cx - size // 20, cy - size // 20,
                      cx + size // 20, cy + size // 20], fill="#E8F4FD")
    else:
        try:
            font = ImageFont.truetype("arial.ttf", int(size * 0.95))
        except (OSError, IOError):
            font = ImageFont.load_default()
        bb = draw.textbbox((0, 0), "♫", font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        draw.text((cx - tw // 2 - bb[0], cy - th // 2 - bb[1]),
                  "♫", font=font, fill=ic)
    return _pil_to_pixmap(img)


def _create_note_pixmap(size: int = 36, color: Optional[str] = None) -> QPixmap:
    """绘制单个音乐符号 ♪（品牌logo兜底图案，透明背景、随主题变色）"""
    ic = color or COLORS.get("icon_main", "#4A90E2")
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", int(size * 0.9))
    except (OSError, IOError):
        font = ImageFont.load_default()
    bb = draw.textbbox((0, 0), "♪", font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cx = cy = size // 2
    draw.text((cx - tw // 2 - bb[0], cy - th // 2 - bb[1]),
              "♪", font=font, fill=ic)
    return _pil_to_pixmap(img)


def _make_font(size: int = 10, bold: bool = False) -> QFont:
    font = QFont("Microsoft YaHei", size)
    font.setBold(bold)
    return font

# =====================================================================

class NoFocusDelegate(QStyledItemDelegate):
    def paint(self, painter: Any, option: Any, index: Any) -> None:
        opt = QStyleOptionViewItem(option)
        opt.state &= ~QStyle.StateFlag.State_HasFocus  # type: ignore[operator]
        super().paint(painter, opt, index)


# =====================================================================

class TitleBar(QWidget):
    HEIGHT: int = 38

    def __init__(self, parent: "MusicPlayer") -> None:
        super().__init__(parent)
        self.main_win: "MusicPlayer" = parent
        self.setFixedHeight(self.HEIGHT)
        self._drag_pos: Optional[QPoint] = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 6, 0)
        layout.setSpacing(0)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(18, 18)
        layout.addWidget(self.icon_label)
        layout.addSpacing(8)
        self.title_label = QLabel(parent.custom_title)
        self.title_label.setFont(_make_font(10, bold=True))
        layout.addWidget(self.title_label)
        layout.addStretch()
        self.btn_min = self._btn("─", 40)
        self.btn_min.clicked.connect(self.main_win.showMinimized)
        self.btn_max = self._btn("□", 40)
        self.btn_max.clicked.connect(self._toggle_max)
        self.btn_close = self._btn("✕", 40)
        self.btn_close.clicked.connect(self.main_win.close)

    def _btn(self, text: str, w: int) -> QPushButton:
        b = QPushButton(text)
        b.setFixedSize(w, 28)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = self.layout()
        if lay is not None:
            lay.addWidget(b)
        return b

    def _toggle_max(self) -> None:
        if self.main_win.isMaximized():
            self.main_win.showNormal()
            self.btn_max.setText("□")
        else:
            self.main_win.showMaximized()
            self.btn_max.setText("❐")

    def update_max_btn(self) -> None:
        self.btn_max.setText("❐" if self.main_win.isMaximized() else "□")

    def mousePressEvent(self, e: QMouseEvent) -> None:
        child = self.childAt(e.position().toPoint())
        if isinstance(child, QPushButton):
            e.ignore()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - \
                self.main_win.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        drag_pos = self._drag_pos
        if drag_pos is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            if self.main_win.isMaximized():
                self.main_win.showNormal()
                self.btn_max.setText("□")
                ratio = e.globalPosition().x() / max(1, self.main_win.width())
                new_pos = QPoint(int(self.main_win.width() * ratio), drag_pos.y())
                self._drag_pos = new_pos
                self.main_win.move(e.globalPosition().toPoint() - new_pos)
            else:
                self.main_win.move(e.globalPosition().toPoint() - drag_pos)
            e.accept()

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        self._drag_pos = None

    def mouseDoubleClickEvent(self, e: QMouseEvent) -> None:
        child = self.childAt(e.position().toPoint())
        if isinstance(child, QPushButton):
            e.ignore()
            return
        self._toggle_max()

    def apply_theme(self, c: Dict[str, str], title_bg: str, title_text: str) -> None:
        self.setStyleSheet(f"background-color:{title_bg};")
        self.title_label.setStyleSheet(f"color:{title_text};background:transparent;")
        self.icon_label.setStyleSheet("background:transparent;")
        base = (f"QPushButton{{border:none;border-radius:4px;padding:4px 10px;"
                f"font-size:13px;color:{title_text};background:transparent;}}"
                f"QPushButton:hover{{background:{c['card_dark']};}}")
        self.btn_min.setStyleSheet(base)
        self.btn_max.setStyleSheet(base)
        self.btn_close.setStyleSheet(base +
                                     "QPushButton:hover{background:#E81123;color:#FFF;}")


# =====================================================================
# ★★★ 歌词浮层：可拖动 + 右下角可缩放 + 鼠标捕获（快速拖动不丢事件）★★★
# =====================================================================
class LyricFrame(QFrame):
    EDGE: int = 14
    MIN_W: int = 200
    MIN_H: int = 60

    def __init__(self, parent: QWidget, on_change: Optional[Any] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags( Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool )
        self.on_change = on_change
        self._drag_offset: Optional[QPoint] = None
        self._resizing: bool = False
        self._resize_dir: int = 0
        self._start_geo: Optional[QRect] = None
        self._start_pos: Optional[QPoint] = None
        self.setMouseTracking(True)

    def watch_child(self, child: QWidget) -> None:
        """让子控件（歌词文本）的鼠标事件也交给浮层处理，保证中部可拖动"""
        child.setMouseTracking(True)
        child.installEventFilter(self)

    def _at_edge(self, pos: QPoint) -> int:
        d = 0
        if pos.x() >= self.width() - self.EDGE:
            d |= 1  # 右
        if pos.y() >= self.height() - self.EDGE:
            d |= 2  # 下
        return d

    # ---- 按下：进入拖动/缩放状态并捕获鼠标 ----
    def _begin_press(self, e: QMouseEvent) -> None:
        # ★ 把本地坐标换算到浮层自身的坐标系（子控件事件时坐标不同）★
        pos = self.mapFromGlobal(e.globalPosition().toPoint())
        d = self._at_edge(pos)
        if d:
            self._resizing = True
            self._resize_dir = d
            self._start_geo = QRect(self.geometry())
            self._start_pos = QPoint(int(e.globalPosition().x()),
                                     int(e.globalPosition().y()))
        else:
            self._drag_offset = e.globalPosition().toPoint() - \
                self.frameGeometry().topLeft()
        self.grabMouse()   # ★ 关键：捕获鼠标，移出浮层也不会丢事件 ★
        e.accept()

    # ---- 移动：拖动 / 缩放 ----
    def _handle_move(self, e: QMouseEvent) -> None:
        if self._resizing and self._start_geo is not None \
                and self._start_pos is not None:
            cur = e.globalPosition().toPoint()
            delta = cur - self._start_pos
            g = self._start_geo
            w, h = g.width(), g.height()
            if self._resize_dir & 1:
                w = max(self.MIN_W, g.width() + delta.x())
            if self._resize_dir & 2:
                h = max(self.MIN_H, g.height() + delta.y())
            self.setGeometry(g.x(), g.y(), w, h)
            e.accept()
            return
        if self._drag_offset is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            # frameGeometry().topLeft() 已是父容器坐标，global-offset 直接就是新位置
            # ★ 不要再 mapFromGlobal 二次换算（这是拖不动的根因）★
            new_top = e.globalPosition().toPoint() - self._drag_offset
            self.move(new_top)
            e.accept()
            return
        # 非拖动状态：根据位置显示边缘光标（本地坐标）
        pos = self.mapFromGlobal(e.globalPosition().toPoint())
        self.setCursor(Qt.CursorShape.SizeFDiagCursor
                       if self._at_edge(pos)
                       else Qt.CursorShape.ArrowCursor)

    # ---- 抬起：结束并归还鼠标 ----
    def _end_press(self) -> None:
        had_change = self._resizing or self._drag_offset is not None
        self._drag_offset = None
        self._resizing = False
        self._start_geo = None
        self._start_pos = None
        self.releaseMouse()   # ★ 与 grabMouse 成对出现 ★
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if had_change and self.on_change is not None:
            try:
                self.on_change()
            except (RuntimeError, TypeError):
                pass

    # ---- 本控件自身的鼠标事件 ----
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._begin_press(e)
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        self._handle_move(e)

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        self._end_press()
        super().mouseReleaseEvent(e)

    # ---- 子控件（歌词文本）的鼠标事件经由这里转发 ----
    def eventFilter(self, obj: Any, event: QEvent) -> bool:
        et = event.type()
        if et == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                self._begin_press(event)
                return True
        elif et == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            self._handle_move(event)
            return True
        elif et == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            self._end_press()
            return True
        elif et == QEvent.Type.Leave:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        return super().eventFilter(obj, event)

# =====================================================================
# 设置对话框
# =====================================================================
