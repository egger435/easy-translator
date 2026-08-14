"""软件信息与简明使用说明窗口。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.popup.animation import (
    center_on_cursor_screen,
    show_animated,
    stop_show_animation,
)
from core.popup.base import POPUP_SHADOW_MARGIN, paint_popup_surface
from core.theme import DARK, Theme


class AboutWindow(QWidget):
    """展示软件用途、当前快捷键和主要交互方式。"""

    def __init__(self, hotkey: str, theme: Theme | None = None) -> None:
        super().__init__(
            None,
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self._theme = theme or DARK
        self._drag_offset: QPoint | None = None
        self._shown_once = False
        self.setWindowTitle("关于 Easy Translator")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(460, 370)

        title = QLabel("关于")
        title.setStyleSheet(
            f"color:{self._theme.text}; font:700 17pt 'Microsoft YaHei UI','Segoe UI';"
        )
        close_button = QPushButton("✕")
        close_button.setFixedSize(32, 30)
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.setStyleSheet(
            f"""
            QPushButton {{
                color:{self._theme.text}; background:transparent; border:none;
                border-radius:8px; font:14pt 'Segoe UI';
            }}
            QPushButton:hover {{ background:{self._theme.danger_soft_hover}; color:{self._theme.danger_hover}; }}
            QPushButton:pressed {{ background:{self._theme.danger_soft_pressed}; }}
            """
        )
        close_button.clicked.connect(self.close)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(close_button)

        logo = QLabel("E")
        logo.setAlignment(Qt.AlignCenter)
        logo.setFixedSize(48, 48)
        logo.setStyleSheet(
            f"""
            color:{self._theme.selection_text}; background:{self._theme.accent};
            border:1px solid {self._theme.accent_border}; border-radius:13px;
            font:700 21pt 'Segoe UI';
            """
        )
        product_name = QLabel("Easy Translator")
        product_name.setStyleSheet(
            f"color:{self._theme.text}; font:700 14pt 'Segoe UI','Microsoft YaHei UI';"
        )
        description = QLabel("桌面划词翻译与单词学习工具")
        description.setStyleSheet(
            f"color:{self._theme.muted}; font:9pt 'Microsoft YaHei UI','Segoe UI';"
        )
        product_text = QVBoxLayout()
        product_text.setSpacing(3)
        product_text.addWidget(product_name)
        product_text.addWidget(description)

        product_card = QFrame()
        product_card.setObjectName("aboutProductCard")
        product_card.setStyleSheet(
            f"""
            QFrame#aboutProductCard {{
                background:transparent;
                border:none;
            }}
            """
        )
        product = QHBoxLayout(product_card)
        product.setContentsMargins(0, 4, 0, 4)
        product.setSpacing(12)
        product.addWidget(logo)
        product.addLayout(product_text)
        product.addStretch()

        usage_title = QLabel("使用方式")
        usage_title.setStyleSheet(
            f"color:{self._theme.text}; font:600 11pt 'Microsoft YaHei UI','Segoe UI';"
        )

        usage_card = QFrame()
        usage_card.setObjectName("aboutUsageCard")
        usage_card.setStyleSheet(
            f"""
            QFrame#aboutUsageCard {{
                background:{self._theme.surface};
                border:1px solid {self._theme.row_border};
                border-radius:11px;
            }}
            """
        )
        usage_layout = QVBoxLayout(usage_card)
        usage_layout.setContentsMargins(12, 9, 12, 9)
        usage_layout.setSpacing(5)
        shortcut = " + ".join(part.strip().upper() for part in hotkey.split("+"))
        steps = (
            f"选中文字，按 {shortcut} 直接翻译",
            f"未选中文字，按 {shortcut} 打开输入窗口",
            "悬停英文单词，查看释义或加入单词本",
            "右键托盘图标，打开单词表与设置",
        )
        for index, text in enumerate(steps, 1):
            usage_layout.addLayout(self._usage_row(index, text))

        footer = QLabel("Egger & codex")
        footer.setAlignment(Qt.AlignCenter)
        footer.setStyleSheet(
            f"color:{self._theme.accent_text}; font:600 9pt 'Segoe UI';"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            24 + POPUP_SHADOW_MARGIN,
            18 + POPUP_SHADOW_MARGIN,
            24 + POPUP_SHADOW_MARGIN,
            18 + POPUP_SHADOW_MARGIN,
        )
        layout.setSpacing(11)
        layout.addLayout(header)
        layout.addWidget(product_card)
        layout.addWidget(usage_title)
        layout.addWidget(usage_card)
        layout.addStretch()
        layout.addWidget(footer)

    def _usage_row(self, index: int, text: str) -> QHBoxLayout:
        number = QLabel(str(index))
        number.setAlignment(Qt.AlignCenter)
        number.setFixedSize(22, 22)
        number.setStyleSheet(
            f"""
            color:{self._theme.accent_text}; background:{self._theme.accent_soft};
            border:1px solid {self._theme.accent_border}; border-radius:11px;
            font:600 8.5pt 'Segoe UI';
            """
        )
        content = QLabel(text)
        content.setTextInteractionFlags(Qt.TextSelectableByMouse)
        content.setStyleSheet(
            f"color:{self._theme.text_soft}; font:9.5pt 'Microsoft YaHei UI','Segoe UI';"
        )
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)
        row.addWidget(number)
        row.addWidget(content)
        row.addStretch()
        return row

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(painter, self.rect(), self._theme, radius=15)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and event.position().y() <= 62:
            stop_show_animation(self)
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def show_window(self) -> None:
        if not self._shown_once:
            center_on_cursor_screen(self)
            self._shown_once = True
        show_animated(self, duration=160)
        self.raise_()
        self.activateWindow()
