"""开机强制单词复习窗口。"""

from __future__ import annotations

import random
import re

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCloseEvent, QKeyEvent, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from core.theme import DARK, Theme, color
from core.popup.animation import show_animated
from core.popup.base import POPUP_SHADOW_MARGIN, paint_popup_surface
from core.morphology import base_form


class StartupReviewWindow(QWidget):
    """完成全部抽中单词前不能关闭的开机复习窗口。"""

    completed = Signal()

    def __init__(
        self, entries: list[dict[str, str]], theme: Theme | None = None
    ) -> None:
        super().__init__(
            None,
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._theme = theme or DARK
        self.setWindowTitle("今日单词复习")
        self._expanded_size = QSize(460, 320)
        self._compact_size = QSize(280, 74)
        self.setFixedSize(self._expanded_size)
        self._allow_close = False
        self._compact = False
        self._expanded_position: QPoint | None = None
        self._drag_offset: QPoint | None = None
        self._question_mode_text = ""
        self._questions = build_questions(entries)
        self._index = 0

        self._progress = QLabel()
        self._progress.setStyleSheet(f"color:{self._theme.muted}; font:9.5pt 'Segoe UI';")
        self._mode = QLabel()
        self._mode.setStyleSheet(f"color:{self._theme.accent_text}; font:600 9.5pt 'Microsoft YaHei UI';")
        self._prompt = QLabel()
        self._prompt.setAlignment(Qt.AlignCenter)
        self._prompt.setWordWrap(True)
        self._prompt.setStyleSheet(
            f"color:{self._theme.text}; font:700 18pt 'Segoe UI','Microsoft YaHei UI'; padding:7px;"
        )
        self._clue = QLabel()
        self._clue.setAlignment(Qt.AlignCenter)
        self._clue.setWordWrap(True)
        self._clue.setStyleSheet(
            f"color:{self._theme.muted}; font:10pt 'Segoe UI','Microsoft YaHei UI'; padding:2px;"
        )
        self._feedback = QLabel()
        self._feedback.setAlignment(Qt.AlignCenter)
        self._feedback.setWordWrap(True)
        self._feedback.setStyleSheet(
            f"color:{self._theme.warning}; font:10pt 'Segoe UI','Microsoft YaHei UI'; padding:3px;"
        )

        self._answer = QLineEdit()
        self._answer.setAlignment(Qt.AlignCenter)
        self._answer.setPlaceholderText("输入英文单词")
        self._answer.setMaximumWidth(330)
        self._answer.setStyleSheet(
            f"""
            QLineEdit {{
                color:{self._theme.text}; background:{self._theme.surface};
                border:1px solid {self._theme.border}; border-radius:8px;
                padding:7px 11px; font:11pt 'Segoe UI';
                selection-background-color:{self._theme.selection};
                selection-color:{self._theme.selection_text};
            }}
            QLineEdit:focus {{ border-color:{self._theme.accent_border}; }}
            """
        )

        self._submit = QPushButton("确认")
        self._spelling_unknown = QPushButton("不会")
        self._know = QPushButton("认识")
        self._unknown = QPushButton("不认识")
        self._continue = QPushButton("继续")
        for button in (
            self._submit,
            self._spelling_unknown,
            self._know,
            self._unknown,
            self._continue,
        ):
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(34)
            button.setStyleSheet(
                f"""
                QPushButton {{
                    color:{self._theme.text}; background:{self._theme.accent_soft};
                    border:1px solid {self._theme.accent_border}; border-radius:8px;
                    padding:5px 15px; font:10pt 'Microsoft YaHei UI';
                }}
                QPushButton:hover {{ background:{self._theme.accent_soft_hover}; }}
                QPushButton:pressed {{ background:{self._theme.accent_soft_pressed}; }}
                """
            )

        self._collapse_button = QPushButton("−")
        self._collapse_button.setObjectName("reviewCollapseButton")
        self._collapse_button.setToolTip("缩成置顶悬浮窗口")
        self._collapse_button.setCursor(Qt.PointingHandCursor)
        self._collapse_button.setFixedSize(36, 28)
        self._style_collapse_button(compact=False)

        top = QHBoxLayout()
        top.addWidget(self._mode)
        top.addStretch()
        top.addWidget(self._progress)
        top.addSpacing(4)
        top.addWidget(self._collapse_button)
        choices = QHBoxLayout()
        choices.addStretch()
        choices.addWidget(self._unknown)
        choices.addWidget(self._know)
        choices.addWidget(self._spelling_unknown)
        choices.addWidget(self._submit)
        choices.addWidget(self._continue)
        choices.addStretch()

        self._content = QWidget()
        self._content.setStyleSheet("background:transparent;")
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)
        content_layout.addStretch()
        content_layout.addWidget(self._prompt)
        content_layout.addWidget(self._clue)
        content_layout.addWidget(self._feedback)
        content_layout.addWidget(self._answer, 0, Qt.AlignHCenter)
        content_layout.addSpacing(3)
        content_layout.addLayout(choices)
        content_layout.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            22 + POPUP_SHADOW_MARGIN,
            14 + POPUP_SHADOW_MARGIN,
            22 + POPUP_SHADOW_MARGIN,
            16 + POPUP_SHADOW_MARGIN,
        )
        layout.setSpacing(5)
        layout.addLayout(top)
        layout.addWidget(self._content, 1)

        self._answer.returnPressed.connect(self._submit_spelling)
        self._submit.clicked.connect(self._submit_spelling)
        self._spelling_unknown.clicked.connect(self._reveal_spelling_answer)
        self._know.clicked.connect(self._next_question)
        self._unknown.clicked.connect(self._reveal_meaning)
        self._continue.clicked.connect(self._next_question)
        self._collapse_button.clicked.connect(self._toggle_compact)
        self._render_question()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(painter, self.rect(), self._theme, radius=14)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        # Esc、Alt+F4 等都不能绕过本轮学习。
        if event.key() == Qt.Key_Escape:
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._allow_close:
            event.accept()
        else:
            event.ignore()
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._compact and event.button() == Qt.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._compact
            and self._drag_offset is not None
            and event.buttons() & Qt.LeftButton
        ):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def show_review(self) -> None:
        if not self._questions:
            self._finish()
            return
        if not self.isVisible():
            if self._compact:
                self._position_compact()
            else:
                screen = QApplication.primaryScreen().availableGeometry()
                self.move(screen.center() - self.rect().center())
        show_animated(self, duration=170)
        self.raise_()
        self.activateWindow()

    def _toggle_compact(self) -> None:
        """在完整测验页和可拖动的置顶悬浮条之间切换。"""
        if self._compact:
            self._compact = False
            self.setFixedSize(self._expanded_size)
            self._content.show()
            self._mode.setText(self._question_mode_text)
            self._collapse_button.setText("−")
            self._collapse_button.setFixedSize(36, 28)
            self._collapse_button.setToolTip("缩成置顶悬浮窗口")
            self._style_collapse_button(compact=False)
            if self._expanded_position is not None:
                self.move(self._expanded_position)
            self._keep_inside_screen()
            if self._answer.isVisible() and self._answer.isEnabled():
                self._answer.setFocus()
            return

        self._compact = True
        self._expanded_position = self.pos()
        self._content.hide()
        self._mode.setText("今日复习")
        self._collapse_button.setText("继续学习")
        self._collapse_button.setFixedSize(82, 30)
        self._collapse_button.setToolTip("继续单词测验")
        self._style_collapse_button(compact=True)
        self.setFixedSize(self._compact_size)
        self._position_compact()

    def _style_collapse_button(self, *, compact: bool) -> None:
        """完整窗口用清晰的次按钮；悬浮窗口用高对比主按钮。"""
        if compact:
            text = self._theme.selection_text
            background = self._theme.accent
            hover = self._theme.accent_hover
            pressed = self._theme.accent_pressed
            border = self._theme.accent_border
        else:
            text = self._theme.secondary_button_text
            background = self._theme.secondary_button
            hover = self._theme.secondary_button_hover
            pressed = self._theme.accent_soft_pressed
            border = self._theme.secondary_button_border
        self._collapse_button.setStyleSheet(
            f"""
            QPushButton#reviewCollapseButton {{
                color:{text}; background-color:{background};
                border:1px solid {border}; border-radius:7px;
                padding:0; font:600 9.5pt 'Microsoft YaHei UI';
            }}
            QPushButton#reviewCollapseButton:hover {{
                color:{text}; background-color:{hover};
                border-color:{self._theme.accent_border};
            }}
            QPushButton#reviewCollapseButton:pressed {{
                color:{text}; background-color:{pressed};
            }}
            """
        )

    def _position_compact(self) -> None:
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        self.move(available.right() - self.width() - 20, available.top() + 20)

    def _keep_inside_screen(self) -> None:
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        x = min(max(self.x(), available.left()), available.right() - self.width() + 1)
        y = min(max(self.y(), available.top()), available.bottom() - self.height() + 1)
        self.move(x, y)

    def _render_question(self) -> None:
        if self._index >= len(self._questions):
            self._finish()
            return
        question = self._questions[self._index]
        total = len(self._questions)
        self._progress.setText(f"{self._index + 1} / {total}")
        self._feedback.clear()
        is_spelling = question["type"] == "spelling"
        self._answer.setVisible(is_spelling)
        self._submit.setVisible(is_spelling)
        self._spelling_unknown.setVisible(is_spelling)
        self._know.setVisible(not is_spelling)
        self._unknown.setVisible(not is_spelling)
        self._continue.hide()
        if is_spelling:
            word = question["answer"]
            self._question_mode_text = "拼写"
            self._mode.setText(self._question_mode_text)
            self._prompt.setText(question["meaning"])
            letters = re.findall(r"[A-Za-z]", word)
            first_letter = letters[0] if letters else word[0]
            self._clue.setText(
                f"{first_letter} 开头 · {len(letters)} 个字母"
            )
            self._answer.clear()
            self._answer.setFocus()
        else:
            self._question_mode_text = "认识吗？"
            self._mode.setText(self._question_mode_text)
            self._prompt.setText(question["word"])
            self._clue.setText("判断是否认识")

    def _submit_spelling(self) -> None:
        question = self._questions[self._index]
        if self._answer.text().strip().casefold() == question["answer"].casefold():
            self._feedback.setStyleSheet(
                f"color:{self._theme.success}; font:10pt 'Microsoft YaHei UI'; padding:3px;"
            )
            self._feedback.setText("正确")
            self._answer.setEnabled(False)
            self._submit.hide()
            self._spelling_unknown.hide()
            self._continue.show()
            self._continue.setFocus()
        else:
            self._feedback.setStyleSheet(
                f"color:{self._theme.danger}; font:10pt 'Microsoft YaHei UI'; padding:3px;"
            )
            self._feedback.setText("还不对，再试一次")
            self._answer.selectAll()
            self._answer.setFocus()

    def _reveal_spelling_answer(self) -> None:
        question = self._questions[self._index]
        answer = question["answer"]
        self._feedback.setStyleSheet(
            f"color:{self._theme.warning}; font:10pt 'Microsoft YaHei UI'; padding:3px;"
        )
        self._feedback.setText(f"答案：{answer}")
        self._answer.setText(answer)
        self._answer.setEnabled(False)
        self._submit.hide()
        self._spelling_unknown.hide()
        self._continue.show()
        self._continue.setFocus()

    def _reveal_meaning(self) -> None:
        question = self._questions[self._index]
        self._feedback.setStyleSheet(
            f"color:{self._theme.warning}; font:10pt 'Microsoft YaHei UI'; padding:3px;"
        )
        self._feedback.setText(question["meaning"] or "暂时没有中文释义")
        self._know.hide()
        self._unknown.hide()
        self._continue.show()

    def _next_question(self) -> None:
        self._answer.setEnabled(True)
        self._index += 1
        self._render_question()

    def _finish(self) -> None:
        self._allow_close = True
        self.completed.emit()
        self.close()


def build_questions(
    entries: list[dict[str, str]], rng: random.Random | None = None
) -> list[dict[str, str]]:
    """尽量生成一半拼写、一半认识判断；无释义词只能进入判断题。"""
    rng = rng or random.Random()
    items = [dict(item) for item in entries]
    rng.shuffle(items)
    spelling_target = min(5, len(items) // 2)
    with_meaning = [item for item in items if item.get("meaning", "").strip()]
    spelling = with_meaning[:spelling_target]
    spelling_words = {item["word"].casefold() for item in spelling}
    recognition = [
        item for item in items if item["word"].casefold() not in spelling_words
    ]
    questions = [
        dict(
            item,
            type="spelling",
            answer=item["word"] if item.get("is_lemma") else base_form(item["word"]),
        )
        for item in spelling
    ]
    questions.extend(dict(item, type="recognition") for item in recognition)
    rng.shuffle(questions)
    return questions
