"""轻量窗口出现动画。"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QParallelAnimationGroup,
    QPropertyAnimation,
)
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QWidget


def center_on_cursor_screen(widget: QWidget) -> None:
    """将窗口首次放到光标所在屏幕中央。"""
    screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
    available = screen.availableGeometry()
    frame = widget.frameGeometry()
    frame.moveCenter(available.center())
    widget.move(frame.topLeft())


def stop_show_animation(widget: QWidget) -> None:
    """停止未完成的出现动画，并恢复稳定显示状态。"""
    animation = getattr(widget, "_show_animation", None)
    if animation is not None:
        animation.stop()
        animation.deleteLater()
        widget._show_animation = None
    widget.setWindowOpacity(1.0)


def show_animated(
    widget: QWidget, *, duration: int = 150, slide_y: int = 0
) -> None:
    """从透明状态淡入；可选从下方向上轻滑。"""
    target = QPoint(widget.pos())
    if widget.isVisible():
        stop_show_animation(widget)
        widget.move(target)
        widget.show()
        return

    stop_show_animation(widget)
    start = target + QPoint(0, slide_y)
    if slide_y:
        widget.move(start)
    widget.setWindowOpacity(0.0)
    widget.show()

    group = QParallelAnimationGroup(widget)
    opacity = QPropertyAnimation(widget, b"windowOpacity", group)
    opacity.setDuration(duration)
    opacity.setStartValue(0.0)
    opacity.setEndValue(1.0)
    opacity.setEasingCurve(QEasingCurve.OutCubic)
    group.addAnimation(opacity)

    if slide_y:
        position = QPropertyAnimation(widget, b"pos", group)
        position.setDuration(duration)
        position.setStartValue(start)
        position.setEndValue(target)
        position.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(position)

    def finish() -> None:
        widget.setWindowOpacity(1.0)
        if slide_y:
            widget.move(target)
        if getattr(widget, "_show_animation", None) is group:
            widget._show_animation = None
        group.deleteLater()

    group.finished.connect(finish)
    widget._show_animation = group
    group.start()
