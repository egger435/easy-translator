"""悬浮弹窗基类：无边框、置顶、不抢焦点、半透明、定位。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from core.popup.animation import show_animated, stop_show_animation
from core.theme import Theme, color


POPUP_SHADOW_MARGIN = 4


def paint_popup_surface(
    painter: QPainter,
    rect: QRect,
    theme: Theme,
    *,
    radius: int = 14,
    background: tuple[int, int, int, int] | None = None,
) -> QRect:
    """绘制统一的柔和分层阴影、圆角背景和边框。"""
    painter.setRenderHint(QPainter.Antialiasing)
    shadow = color(theme.shadow)
    painter.setPen(Qt.NoPen)
    for inset, opacity in ((0, 0.25), (1, 0.5), (2, 0.85)):
        layer = QColor(shadow)
        layer.setAlpha(max(1, round(shadow.alpha() * opacity)))
        painter.setBrush(layer)
        painter.drawRoundedRect(
            rect.adjusted(inset, inset, -inset, -inset),
            radius + POPUP_SHADOW_MARGIN - inset,
            radius + POPUP_SHADOW_MARGIN - inset,
        )

    surface = rect.adjusted(
        POPUP_SHADOW_MARGIN,
        POPUP_SHADOW_MARGIN,
        -POPUP_SHADOW_MARGIN,
        -POPUP_SHADOW_MARGIN,
    )
    painter.setBrush(color(background or theme.window))
    painter.setPen(QPen(color(theme.border), 1))
    painter.drawRoundedRect(surface, radius, radius)
    return surface


class BasePopup(QWidget):
    """无边框置顶弹窗基类。"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint          # 无边框
            | Qt.WindowStaysOnTopHint       # 始终置顶
            | Qt.Tool                       # 不显示在任务栏
            | Qt.WindowDoesNotAcceptFocus   # 不抢焦点
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)  # 半透明 + 圆角
        self.setAttribute(Qt.WA_StyledBackground, True)       # 允许 QSS 背景

    def show_near_position(
        self, x: int, y: int, offset: tuple[int, int] = (15, 15)
    ) -> None:
        """在指定屏幕坐标附近显示，靠近屏幕边缘时自动翻转。"""
        was_visible = self.isVisible()
        self.adjustSize()
        screen = QApplication.screenAt(QPoint(x, y)) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        size = self.size()
        px = x + offset[0]
        py = y + offset[1]
        if px + size.width() > avail.right():
            px = x - size.width() - offset[0]
        if py + size.height() > avail.bottom():
            py = y - size.height() - offset[1]
        # 当内容比预期更长，或窗口贴近屏幕边缘时，最终位置仍限制在可用区域内。
        px = min(max(px, avail.left()), max(avail.left(), avail.right() - size.width() + 1))
        py = min(max(py, avail.top()), max(avail.top(), avail.bottom() - size.height() + 1))
        self.move(px, py)
        if was_visible:
            stop_show_animation(self)
            self.show()
        else:
            show_animated(self, duration=140, slide_y=6)
        self.raise_()

    def show_near_cursor(self, offset: tuple[int, int] = (15, 15)) -> None:
        """在光标附近显示。"""
        c = QCursor.pos()
        self.show_near_position(c.x(), c.y(), offset)
