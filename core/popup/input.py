"""无选中文本时使用的手动翻译输入窗口。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from core.theme import DARK, Theme, color
from core.popup.animation import show_animated
from core.popup.base import POPUP_SHADOW_MARGIN, paint_popup_surface


class TranslationInputPopup(QWidget):
    """可获得焦点的多行输入窗口，在光标附近提交手动翻译。"""

    submitted = Signal(str)

    def __init__(self, width: int = 420, theme: Theme | None = None) -> None:
        super().__init__(
            None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self.setObjectName("translationInput")
        self._theme = theme or DARK
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(max(int(width), 300))
        self._anchor: QPoint | None = None
        # QSS 内边距和字体在 Windows/Qt 下的实际单行紧凑高度。
        self._editor_min_height = 64
        self._editor_max_height = 220

        title = QLabel("输入要翻译的文本")
        title.setStyleSheet(
            f"color: {self._theme.text}; font: 600 11pt 'Segoe UI', 'Microsoft YaHei UI'; "
            "background: transparent;"
        )

        hint = QLabel("自动识别中英文 · Ctrl + Enter 翻译 · Esc 关闭")
        hint.setStyleSheet(
            f"color: {self._theme.muted}; font: 9pt 'Segoe UI', 'Microsoft YaHei UI'; "
            "background: transparent;"
        )

        self._editor = QPlainTextEdit()
        self._editor.setPlaceholderText("在这里输入文本…")
        self._editor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._editor.setFixedHeight(self._editor_min_height)
        self._editor.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._editor.setStyleSheet(
            f"""
            QPlainTextEdit {{
                color: {self._theme.text};
                background: {self._theme.surface};
                border: 1px solid {self._theme.border};
                border-radius: 9px;
                padding: 10px;
                font: 11pt 'Segoe UI', 'Microsoft YaHei UI';
                selection-background-color: {self._theme.selection};
                selection-color: {self._theme.selection_text};
            }}
            QPlainTextEdit:focus {{
                border-color: {self._theme.accent_border};
                background: {self._theme.surface_alt};
            }}
            """
        )
        self._editor.installEventFilter(self)

        self._cancel_button = QPushButton("取消")
        self._cancel_button.setObjectName("cancelButton")
        self._translate_button = QPushButton("翻译")
        for button in (self._cancel_button, self._translate_button):
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(34)

        self._cancel_button.setStyleSheet(
            f"""
            QPushButton#cancelButton:enabled {{
                color: {self._theme.secondary_button_text};
                background-color: {self._theme.secondary_button};
                border: 1px solid {self._theme.secondary_button_border};
                border-radius: 8px; padding: 6px 18px;
                font: 600 10pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            QPushButton#cancelButton:hover {{
                color: {self._theme.secondary_button_text};
                background-color: {self._theme.secondary_button_hover};
                border-color: {self._theme.accent_border};
            }}
            QPushButton#cancelButton:pressed {{
                background-color: {self._theme.accent_soft_pressed};
            }}
            """
        )
        self._translate_button.setStyleSheet(
            f"""
            QPushButton {{
                color: {self._theme.selection_text}; background: {self._theme.accent};
                border: 1px solid {self._theme.accent_border};
                border-radius: 8px; padding: 6px 20px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {self._theme.accent_hover}; }}
            QPushButton:pressed {{ background: {self._theme.accent_pressed}; }}
            QPushButton:disabled {{
                color: {self._theme.disabled}; background: {self._theme.surface_alt};
                border-color: {self._theme.border};
            }}
            """
        )
        self._translate_button.setEnabled(False)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addStretch()
        buttons.addWidget(self._cancel_button)
        buttons.addWidget(self._translate_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            18 + POPUP_SHADOW_MARGIN,
            16 + POPUP_SHADOW_MARGIN,
            18 + POPUP_SHADOW_MARGIN,
            16 + POPUP_SHADOW_MARGIN,
        )
        layout.setSpacing(8)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addSpacing(3)
        layout.addWidget(self._editor)
        layout.addSpacing(3)
        layout.addLayout(buttons)

        self._editor.textChanged.connect(self._on_text_changed)
        self._cancel_button.clicked.connect(self.close)
        self._translate_button.clicked.connect(self._submit)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(painter, self.rect(), self._theme, radius=14)

    def eventFilter(self, watched, event) -> bool:
        if watched is self._editor and isinstance(event, QKeyEvent):
            if event.type() == QKeyEvent.KeyPress:
                if event.key() == Qt.Key_Escape:
                    self.close()
                    return True
                if event.key() in (Qt.Key_Return, Qt.Key_Enter) and (
                    event.modifiers() & Qt.ControlModifier
                ):
                    self._submit()
                    return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def _on_text_changed(self) -> None:
        self._translate_button.setEnabled(bool(self.text()))
        QTimer.singleShot(0, self._resize_to_content)

    def _resize_to_content(self) -> None:
        """按换行和自动折行后的文档高度增长，达到上限后启用滚动。"""
        document = self._editor.document()
        document.setTextWidth(max(self._editor.viewport().width(), 1))
        layout = document.documentLayout()
        total_text_height = 0.0
        block = document.begin()
        while block.isValid():
            total_text_height += layout.blockBoundingRect(block).height()
            if total_text_height > self._editor_max_height:
                break
            block = block.next()
        # QSS 的 10px padding 不包含在文档 blockBoundingRect 中。
        chrome = self._editor.frameWidth() * 2 + 20
        desired = int(total_text_height) + chrome
        target = min(max(desired, self._editor_min_height), self._editor_max_height)
        scrollable = desired >= self._editor_max_height
        self._editor.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if scrollable else Qt.ScrollBarAlwaysOff
        )
        if self._editor.height() != target:
            self._editor.setFixedHeight(target)
            self.adjustSize()
        if self.isVisible():
            self._keep_inside_screen()

    def text(self) -> str:
        return self._editor.toPlainText().strip()

    def set_text(self, text: str) -> None:
        self._editor.setPlainText(text)
        self._editor.moveCursor(self._editor.textCursor().MoveOperation.End)

    def _submit(self) -> None:
        text = self.text()
        if not text:
            return
        self._editor.clear()
        self.close()
        self.submitted.emit(text)

    def show_near_cursor(self) -> None:
        self._resize_to_content()
        self.adjustSize()
        self._anchor = QCursor.pos()
        self._position_at_anchor()
        show_animated(self, duration=150, slide_y=6)
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(0, self._focus_editor)

    def _position_at_anchor(self) -> None:
        cursor = self._anchor or QCursor.pos()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = cursor.x() + 15
        y = cursor.y() + 15
        if x + self.width() > avail.right():
            x = cursor.x() - self.width() - 15
        if y + self.height() > avail.bottom():
            y = cursor.y() - self.height() - 15
        x = min(max(x, avail.left()), avail.right() - self.width() + 1)
        y = min(max(y, avail.top()), avail.bottom() - self.height() + 1)
        self.move(x, y)

    def _keep_inside_screen(self) -> None:
        """窗口增高后仍保持在锚点附近，并限制于当前屏幕可用区域。"""
        self._position_at_anchor()

    def _focus_editor(self) -> None:
        self._editor.setFocus(Qt.PopupFocusReason)
