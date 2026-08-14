"""气泡模式弹窗：半透明圆角气泡，译文 + 原文，英文词高亮 + 悬停菜单。

- 背景用 QPainter 绘制圆角半透明深色 + 边框。
- 译文（正常字号）在上，原文（灰色小字）在下。
- 仅英文单词支持悬停高亮，原文档布局不变。
- 悬停英文单词时立即在单词上方弹出二级菜单（自定义不抢焦点浮层）。
- 长文本限制在屏幕可用高度内，译文和原文分别按需滚动。
- 仅点击窗口外关闭，不自动消失。
"""

from __future__ import annotations

import ctypes
import re

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QPolygon, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyle,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.popup.base import POPUP_SHADOW_MARGIN, BasePopup, paint_popup_surface
from core.popup.animation import show_animated
from core.theme import DARK, Theme, color


_LANGUAGE_LABELS = {
    "zh": "中文",
    "en": "English",
    "unknown": "自动检测",
    "auto": "自动检测",
}


def _display_language(value: str | None) -> str:
    text = str(value or "").strip()
    return _LANGUAGE_LABELS.get(text.casefold(), text or "自动检测")


class BubblePopup(BasePopup):
    """半透明毛玻璃风格气泡弹窗。"""

    word_translation_requested = Signal(str, int)
    wordbook_add_requested = Signal(str, str, bool)

    def __init__(self, max_width: int = 420, theme: Theme | None = None) -> None:
        super().__init__()
        self.setObjectName("bubble")
        self._theme = theme or DARK

        max_width = max(int(max_width), 240)
        # 可见外框到卡片保持 10px；额外预留统一阴影绘制区。
        self._margin_h = 10 + POPUP_SHADOW_MARGIN
        self._margin_v = 10 + POPUP_SHADOW_MARGIN
        self._section_margin_h = 8
        self._section_margin_v = 8
        self._section_spacing = 3
        self._content_width = (
            max_width - 2 * self._margin_h - 2 * self._section_margin_h
        )
        self._last_anchor: QPoint | None = None
        self._last_offset = (15, 15)
        self._content_revision = 0
        self._pending_word_translations: set[str] = set()
        self._is_loading = False
        self._is_streaming = False
        self._loading_step = 0

        self._text = _HoverableText(self, base_size=12.0, theme=self._theme)
        self._original = _HoverableText(self, base_size=10.5, theme=self._theme)

        self._translation_caption = self._make_caption("译文")
        self._original_caption = self._make_caption("原文")

        self._translation_section = self._make_text_section(
            "translationSection", self._translation_caption, self._text
        )
        self._original_section = self._make_text_section(
            "originalSection", self._original_caption, self._original
        )
        self._original_section.hide()

        for t in (self._text, self._original):
            t.setReadOnly(True)
            t.setTextInteractionFlags(
                Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
            )
            t.setFrameShape(QFrame.NoFrame)
            t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            # 文本区域会由 _relayout 精确分配尺寸，布局不能忽略其高度，
            # 否则长文本时译文框会与下方“原文”区域重叠。
            t.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            t.setMinimumSize(0, 0)
            t.document().setDocumentMargin(0)
            t.viewport().setMouseTracking(True)
            t.setStyleSheet(
                f"""
                QTextBrowser {{
                    color: {self._theme.text}; background: transparent; border: none;
                    selection-background-color: {self._theme.selection};
                    selection-color: {self._theme.selection_text};
                }}
                QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px 0; }}
                QScrollBar::handle:vertical {{
                    background: {self._theme.scrollbar}; min-height: 24px; border-radius: 4px;
                }}
                QScrollBar::handle:vertical:hover {{ background: {self._theme.scrollbar_hover}; }}
                QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
                QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
                """
            )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self._margin_h, self._margin_v, self._margin_h, self._margin_v
        )
        layout.setSpacing(8)
        layout.addWidget(self._translation_section)
        layout.addWidget(self._original_section)

        self.setMaximumWidth(max_width)

        self._word_menu = _WordMenu(self._theme)
        self._word_menu.translate_requested.connect(self._request_word_translation)
        self._word_menu.add_requested.connect(self.wordbook_add_requested)
        self._text.set_word_menu(self._word_menu)
        self._original.set_word_menu(self._word_menu)

        # 仅点击外部关闭，不自动消失
        self._click_timer = QTimer(self)
        self._click_timer.timeout.connect(self._check_click_outside)
        self._loading_timer = QTimer(self)
        self._loading_timer.setInterval(320)
        self._loading_timer.timeout.connect(self._advance_loading_dots)

    def _make_text_section(
        self, object_name: str, caption: QLabel, text: _HoverableText
    ) -> QFrame:
        section = QFrame(self)
        section.setObjectName(object_name)
        section.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if object_name == "translationSection":
            background = self._theme.surface
            border = self._theme.accent_border
        else:
            background = self._theme.surface_alt
            border = self._theme.secondary_button_border
        section.setStyleSheet(
            f"""
            QFrame#{object_name} {{
                background: {background};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            """
        )
        section_layout = QVBoxLayout(section)
        section_layout.setContentsMargins(
            self._section_margin_h,
            self._section_margin_v,
            self._section_margin_h,
            self._section_margin_v,
        )
        section_layout.setSpacing(self._section_spacing)
        section_layout.addWidget(caption)
        section_layout.addWidget(text)
        return section

    def _make_caption(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"color: {self._theme.muted}; font-family: 'Segoe UI', 'Microsoft YaHei UI'; "
            "font-size: 9pt; font-weight: 600; background: transparent;"
        )
        return label

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(painter, self.rect(), self._theme, radius=14)

    def _style_translation_caption(self, loading: bool) -> None:
        caption_color = self._theme.accent_text if loading else self._theme.muted
        self._translation_caption.setStyleSheet(
            f"color: {caption_color}; font-family: 'Segoe UI', 'Microsoft YaHei UI'; "
            f"font-size: {'9.5pt' if loading else '9pt'}; font-weight: 600; "
            "background: transparent;"
        )

    def _advance_loading_dots(self) -> None:
        if not self._is_loading:
            self._loading_timer.stop()
            return
        dots = "." * self._loading_step
        self._translation_caption.setText(f"正在翻译{dots}")
        self._loading_step = (self._loading_step + 1) % 4

    def set_loading(self, source: str, target: str | None = None) -> None:
        """设置翻译中文本（此状态下悬停交互无效）。"""
        self._is_loading = True
        self._is_streaming = False
        self._loading_step = 0
        direction = (
            f"{_display_language(source)}  →  {_display_language(target)}"
            if target is not None
            else source
        )
        self._text.setPlainText(direction)
        self._content_revision += 1
        self._pending_word_translations.clear()
        # 先用最长状态参与尺寸计算，动画切换点数时窗口宽度不会跳动。
        self._translation_caption.setText("正在翻译...")
        self._style_translation_caption(True)
        self._text.reset_hover()
        self._text.set_interactive(False)
        self._original.setPlainText("")
        self._original.reset_hover()
        self._original.set_interactive(False)
        self._original_caption.setVisible(False)
        self._original.setVisible(False)
        self._original_section.setVisible(False)
        self._relayout()
        self._advance_loading_dots()
        self._loading_timer.start()

    def begin_stream(self, original: str) -> None:
        """收到首个流式片段前，切换为不可交互的增量译文布局。"""
        if self._is_streaming:
            return
        self._is_streaming = True
        self._text.setPlainText("")
        self._text.set_interactive(False)
        self._original.setPlainText(original)
        self._original.set_glossary({}, {})
        self._original.set_interactive(False)
        has_original = bool(original.strip())
        self._original_caption.setVisible(has_original)
        self._original.setVisible(has_original)
        self._original_section.setVisible(has_original)
        self._relayout()

    def append_stream_text(self, text: str) -> None:
        """向当前译文尾部追加一批流式文本。"""
        if not text:
            return
        cursor = QTextCursor(self._text.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        self._relayout()

    def finish_stream(self, *, interrupted: bool = False) -> None:
        """结束流式状态，恢复单词悬停交互。"""
        self._is_loading = False
        self._is_streaming = False
        self._loading_timer.stop()
        self._translation_caption.setText("译文 · 输出中断" if interrupted else "译文")
        self._style_translation_caption(False)
        if interrupted:
            self._translation_caption.setStyleSheet(
                self._translation_caption.styleSheet()
                + f"color: {self._theme.warning};"
            )
        self._text.set_interactive(True)
        self._original.set_interactive(True)
        self._relayout()

    def set_content(
        self,
        translation: str,
        original: str = "",
        difficult_words: dict[str, str] | None = None,
        word_lemmas: dict[str, str] | None = None,
    ) -> None:
        """设置译文、原文以及初始翻译时生成的精选难词释义。"""
        self._is_loading = False
        self._is_streaming = False
        self._loading_timer.stop()
        glossary = difficult_words or {}
        lemmas = word_lemmas or {}
        self._content_revision += 1
        self._pending_word_translations.clear()
        self._text.setPlainText(translation)
        self._translation_caption.setText("译文")
        self._style_translation_caption(False)
        self._text.reset_hover()
        self._text.set_glossary(glossary, lemmas)
        self._text.set_interactive(True)
        if original.strip():
            self._original.setPlainText(original)
            self._original.reset_hover()
            self._original.set_glossary(glossary, lemmas)
            self._original.set_interactive(True)
            self._original_caption.setVisible(True)
            self._original.setVisible(True)
            self._original_section.setVisible(True)
        else:
            self._original.setPlainText("")
            self._original.reset_hover()
            self._original.set_glossary({}, {})
            self._original_caption.setVisible(False)
            self._original.setVisible(False)
            self._original_section.setVisible(False)
        self._relayout()

    def set_difficult_words(
        self,
        difficult_words: dict[str, str],
        word_lemmas: dict[str, str] | None = None,
    ) -> None:
        """正文已显示后补充难词释义与常驻高亮，不重排或替换文本。"""
        self._text.set_glossary(
            difficult_words, word_lemmas, preserve_hover=True
        )
        if not self._original.isHidden():
            self._original.set_glossary(
                difficult_words, word_lemmas, preserve_hover=True
            )

    def _request_word_translation(self, word: str) -> None:
        key = _normalize_english_word(word)
        if not key or key in self._pending_word_translations:
            return
        self._pending_word_translations.add(key)
        self._word_menu.set_translation_loading(word)
        self.word_translation_requested.emit(word, self._content_revision)

    def set_word_translation(
        self, word: str, lemma: str, meaning: str, revision: int
    ) -> None:
        """回写单词释义；只接受当前内容版本的异步结果。"""
        key = _normalize_english_word(word)
        if revision != self._content_revision:
            return
        self._pending_word_translations.discard(key)
        self._text.add_glossary_entry(word, meaning, lemma)
        self._original.add_glossary_entry(word, meaning, lemma)
        self._word_menu.set_translation_result(word, meaning, lemma)

    def set_word_translation_error(
        self, word: str, message: str, revision: int
    ) -> None:
        key = _normalize_english_word(word)
        if revision != self._content_revision:
            return
        self._pending_word_translations.discard(key)
        self._word_menu.set_translation_error(word, message)

    def _measure(self, widget: _HoverableText) -> int:
        text = widget.toPlainText()
        fm = widget.fontMetrics()
        max_w = 0
        for line in text.split("\n"):
            max_w = max(max_w, fm.horizontalAdvance(line))
        return min(int(max_w), self._content_width)

    def _relayout(self) -> None:
        has_original = bool(self._original.toPlainText().strip())
        w1 = self._measure(self._text)
        w2 = self._measure(self._original) if has_original else 0
        caption_w = self._translation_caption.sizeHint().width()
        # +6 余量：fontMetrics 与 QTextDocument 实际布局存在边界差异，避免误换行
        content_w = max(
            min(max(w1, w2, caption_w) + 6, self._content_width),
            150 if self._is_loading else 20,
        )

        self._text.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._text.document().setTextWidth(content_w)
        desired_h1 = max(int(self._text.document().size().height()), 18)

        desired_h2 = 0
        if has_original:
            self._original.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self._original.document().setTextWidth(content_w)
            desired_h2 = max(int(self._original.document().size().height()), 16)

        screen = QApplication.screenAt(
            self.frameGeometry().center() if self.isVisible() else QCursor.pos()
        ) or QApplication.primaryScreen()
        # 留出屏幕上下空间，长文本在卡片内部滚动，不再把窗口撑出屏幕。
        max_popup_h = max(260, min(680, int(screen.availableGeometry().height() * 0.78)))
        section_count = 2 if has_original else 1
        caption_h = self._translation_caption.sizeHint().height()
        if has_original:
            caption_h += self._original_caption.sizeHint().height()
        section_chrome_h = section_count * (
            2 * self._section_margin_v + self._section_spacing
        )
        section_gap_h = (section_count - 1) * self.layout().spacing()
        fixed_h = (
            2 * self._margin_v
            + caption_h
            + section_chrome_h
            + section_gap_h
        )
        text_budget = max(max_popup_h - fixed_h, 80)

        if desired_h1 + desired_h2 <= text_budget:
            h1, h2 = desired_h1, desired_h2
        elif has_original:
            minimum = min(72, text_budget // 2)
            proportional = int(text_budget * desired_h1 / (desired_h1 + desired_h2))
            h1 = min(max(proportional, minimum), text_budget - minimum)
            h2 = text_budget - h1
        else:
            h1, h2 = text_budget, 0

        self._configure_text_box(self._text, content_w, desired_h1, h1)
        if has_original:
            self._configure_text_box(self._original, content_w, desired_h2, h2)

        section_w = content_w + 2 * self._section_margin_h
        translation_chrome_h = (
            2 * self._section_margin_v
            + self._section_spacing
            + self._translation_caption.sizeHint().height()
        )
        self._translation_section.setFixedSize(section_w, translation_chrome_h + h1)
        if has_original:
            original_chrome_h = (
                2 * self._section_margin_v
                + self._section_spacing
                + self._original_caption.sizeHint().height()
            )
            self._original_section.setFixedSize(section_w, original_chrome_h + h2)

        # 使用子控件实际高度直接确定窗口高度。只设 maximumHeight 会在 Qt
        # 布局尚未收敛时压缩父窗口，固定高度的文本框便会互相覆盖。
        popup_h = fixed_h + h1 + (h2 if has_original else 0)
        self.setFixedSize(
            section_w + 2 * self._margin_h, min(popup_h, max_popup_h)
        )
        if self.isVisible() and self._last_anchor is not None:
            # loading 小窗更新成长文本后，重新按原锚点翻转并限制在屏幕内。
            QTimer.singleShot(0, self._reposition_at_anchor)

    @staticmethod
    def _configure_text_box(
        widget: _HoverableText, width: int, desired_height: int, visible_height: int
    ) -> None:
        scrollable = desired_height > visible_height
        widget.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if scrollable else Qt.ScrollBarAlwaysOff
        )
        widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        widget.setFixedSize(width, max(visible_height, 16))
        # 出现纵向滚动条时，为其预留宽度，避免最右侧译文被滚动条盖住。
        scrollbar_width = widget.style().pixelMetric(QStyle.PM_ScrollBarExtent) if scrollable else 0
        widget.document().setTextWidth(max(width - scrollbar_width - 2, 20))

    def _reposition_at_anchor(self) -> None:
        if self.isVisible() and self._last_anchor is not None:
            BasePopup.show_near_position(
                self,
                self._last_anchor.x(),
                self._last_anchor.y(),
                self._last_offset,
            )

    def show_near_position(
        self, x: int, y: int, offset: tuple[int, int] = (15, 15)
    ) -> None:
        self._last_anchor = QPoint(x, y)
        self._last_offset = offset
        super().show_near_position(x, y, offset)
        self._click_timer.start(50)

    def show_near_cursor(self, offset: tuple[int, int] = (15, 15)) -> None:
        super().show_near_cursor(offset)
        self._click_timer.start(50)

    def closeEvent(self, event) -> None:
        self._click_timer.stop()
        self._loading_timer.stop()
        self._word_menu.hide()
        super().closeEvent(event)

    def _check_click_outside(self) -> None:
        if not _mouse_left_down():
            return
        pos = QCursor.pos()
        if not self.frameGeometry().contains(pos) and not self._word_menu.contains_global(pos):
            self.close()


class _WordMenu(QWidget):
    """单词悬停二级菜单：无边框、不抢焦点、置顶。"""

    translate_requested = Signal(str)
    add_requested = Signal(str, str, bool)

    def __init__(self, theme: Theme) -> None:
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setObjectName("wordMenu")
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._theme = theme
        self._anchor: QRect | None = None

        layout = QVBoxLayout(self)
        menu_margin = 8 + POPUP_SHADOW_MARGIN
        layout.setContentsMargins(
            menu_margin, menu_margin, menu_margin, menu_margin
        )
        layout.setSpacing(4)

        self._word_label = QLabel()
        self._word_label.setStyleSheet(
            f"color: {theme.accent_text}; font: 600 10pt 'Segoe UI'; padding: 3px 9px 5px 9px;"
        )
        layout.addWidget(self._word_label)

        self._meaning_label = QLabel()
        self._meaning_label.setWordWrap(True)
        self._meaning_label.setMaximumWidth(260)
        self._meaning_label.setStyleSheet(
            f"color: {theme.text}; font: 10pt 'Segoe UI', 'Microsoft YaHei UI'; "
            "padding: 1px 9px 7px 9px; background: transparent;"
        )
        layout.addWidget(self._meaning_label)

        self._translate_button = QPushButton("翻译")
        self._translate_button.setToolTip("翻译当前单词")
        self._translate_button.setCursor(Qt.PointingHandCursor)
        self._translate_button.setStyleSheet(
            f"""
            QPushButton {{
                color: {theme.text};
                background: {theme.accent_soft};
                border: 1px solid {theme.accent_border};
                padding: 7px 11px;
                text-align: center;
                border-radius: 7px;
                font: 600 10pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            QPushButton:hover {{ background: {theme.accent_soft_hover}; }}
            QPushButton:pressed {{ background: {theme.accent_soft_pressed}; }}
            QPushButton:disabled {{
                color: {theme.disabled}; background: {theme.surface};
                border-color: {theme.border};
            }}
            """
        )
        self._translate_button.clicked.connect(self._on_translate_clicked)
        layout.addWidget(self._translate_button)

        self._add_button = QPushButton("add")
        self._add_button.setToolTip("加入单词本")
        self._add_button.setAccessibleName("加入单词本")
        self._add_button.setCursor(Qt.PointingHandCursor)
        self._add_button.setStyleSheet(
            f"""
            QPushButton {{
                color: {theme.text};
                background: {theme.surface_alt};
                border: 1px solid {theme.accent_border};
                padding: 7px 11px;
                text-align: center;
                border-radius: 7px;
                font: 600 10pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            QPushButton:hover {{
                background: {theme.accent_soft_hover};
            }}
            QPushButton:pressed {{
                background: {theme.accent_soft_pressed};
            }}
            QPushButton:disabled {{
                color: {theme.disabled}; background: {theme.surface};
                border-color: {theme.border};
            }}
            """
        )
        self._add_button.clicked.connect(self._on_add_clicked)
        layout.addWidget(self._add_button)

        self._word = ""
        self._lemma = ""
        self._lemma_known = False
        self._meaning = ""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(
            painter,
            self.rect(),
            self._theme,
            radius=11,
            background=self._theme.menu,
        )

    def set_word(
        self, word: str, meaning: str | None = None, lemma: str | None = None
    ) -> None:
        # 顶层窗口显示期间直接隐藏/显示释义控件，会让 Windows 沿用上一种
        # 内容的最小跟踪尺寸。先隐藏，待布局重新计算后再以新尺寸显示。
        self.hide()
        self._word = word
        self._lemma = lemma or word
        self._lemma_known = lemma is not None
        self._meaning = meaning or ""
        self._word_label.setText(
            f"{word}  →  {self._lemma}"
            if _normalize_english_word(word) != _normalize_english_word(self._lemma)
            else word
        )
        self._meaning_label.setText(meaning or "")
        self._meaning_label.setVisible(bool(meaning))
        self._translate_button.setText("翻译")
        self._translate_button.setEnabled(True)
        self._translate_button.setVisible(not bool(meaning))
        self._add_button.setText("add")
        self._add_button.setEnabled(True)

    def _on_translate_clicked(self) -> None:
        if self._word:
            self.translate_requested.emit(self._word)

    def _on_add_clicked(self) -> None:
        if not self._word:
            return
        self.add_requested.emit(self._lemma, self._meaning, self._lemma_known)
        self._add_button.setText("added")
        self._add_button.setEnabled(False)

    def set_translation_loading(self, word: str) -> None:
        if _normalize_english_word(word) != _normalize_english_word(self._word):
            return
        self._translate_button.setVisible(True)
        self._translate_button.setText("翻译中…")
        self._translate_button.setEnabled(False)
        self._resize_at_current_anchor()

    def set_translation_result(self, word: str, meaning: str, lemma: str) -> None:
        if _normalize_english_word(word) != _normalize_english_word(self._word):
            return
        self.set_word(word, meaning, lemma)
        self._resize_at_current_anchor()

    def set_translation_error(self, word: str, message: str) -> None:
        if _normalize_english_word(word) != _normalize_english_word(self._word):
            return
        self._meaning_label.setText(f"翻译失败：{message}")
        self._meaning_label.setVisible(True)
        self._translate_button.setText("重试")
        self._translate_button.setEnabled(True)
        self._translate_button.setVisible(True)
        self._resize_at_current_anchor()

    def _resize_at_current_anchor(self) -> None:
        if self._anchor is not None:
            self.show_near(self._anchor)

    def contains_global(self, pos: QPoint) -> bool:
        return self.isVisible() and self.frameGeometry().contains(pos)

    def show_near(self, anchor: QRect) -> None:
        self._anchor = QRect(anchor)
        # 顶层菜单不能反复 setFixedSize：Windows 在 DPI 缩放下可能尚未同步
        # 上一次最大尺寸，就收到新的最小尺寸，从而形成 min > max 的冲突。
        # 保持尺寸范围开放，仅 resize 到本次内容的 sizeHint。
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.layout().invalidate()
        self.layout().activate()
        hint = self.layout().sizeHint()
        self.resize(hint)
        screen = QApplication.screenAt(anchor.center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = anchor.left()
        # 二级菜单固定出现在单词上方；靠近屏幕顶边时贴住可用区域顶端。
        y = anchor.top() - self.height() - 8
        x = min(max(x, avail.left() + 4), avail.right() - self.width() - 4)
        y = min(max(y, avail.top() + 4), avail.bottom() - self.height() - 4)
        self.move(x, y)
        show_animated(self, duration=95, slide_y=5)
        self.raise_()


class _RoundedWordHighlight(QWidget):
    """绘制在文本视口上的圆角单词高亮，不参与鼠标命中。"""

    def __init__(self, parent: QWidget, theme: Theme) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.hide()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(color(self._theme.highlight_border), 1))
        painter.setBrush(color(self._theme.highlight))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 5, 5)


class _HoverableText(QTextBrowser):
    """只读文本框：英文词悬停高亮，并立即在其上方显示二级菜单。"""

    def __init__(
        self, parent=None, base_size: float = 12, theme: Theme | None = None
    ) -> None:
        super().__init__(parent)
        self._theme = theme or DARK
        self.setMouseTracking(True)
        font = QFont("Segoe UI")
        font.setPointSizeF(base_size)
        self.setFont(font)

        self._word_menu: _WordMenu | None = None
        self._hover_word = ""
        self._hover_rect: QRect | None = None
        self._menu_shown = False
        self._outside_track_ticks = 0
        self._interactive = True
        self._glossary: dict[str, str] = {}
        self._lemmas: dict[str, str] = {}
        self._difficult_ranges: list[tuple[int, int]] = []

        self._highlight = _RoundedWordHighlight(self.viewport(), self._theme)
        self._highlight_range = (-1, -1)
        self._word_highlighted = False

        self._track_timer = QTimer(self)
        self._track_timer.setInterval(40)
        self._track_timer.timeout.connect(self._track_mouse)
        self.verticalScrollBar().valueChanged.connect(self._cancel_hover_for_scroll)

    def set_word_menu(self, menu: _WordMenu) -> None:
        self._word_menu = menu

    def setPlainText(self, text: str) -> None:
        """替换正文前先清理依赖旧文档位置的状态与缓存。"""
        self.reset_hover()
        self._glossary = {}
        self._lemmas = {}
        self._difficult_ranges = []
        super().setPlainText(text)
        self.viewport().update()

    def set_glossary(
        self,
        glossary: dict[str, str],
        lemmas: dict[str, str] | None = None,
        preserve_hover: bool = False,
    ) -> None:
        """设置难词释义；所有英文词均可交互，只有难词额外显示释义。"""
        if not preserve_hover:
            self.reset_hover()
        self._glossary = {
            _normalize_english_word(word): meaning.strip()
            for word, meaning in glossary.items()
            if isinstance(word, str) and isinstance(meaning, str) and meaning.strip()
        }
        self._lemmas = {
            _normalize_english_word(word): lemma.strip()
            for word, lemma in (lemmas or {}).items()
            if isinstance(word, str) and isinstance(lemma, str) and lemma.strip()
        }
        self._difficult_ranges = [
            (match.start(), match.end())
            for match in _ENGLISH_WORD_RE.finditer(self.toPlainText())
            if _normalize_english_word(match.group()) in self._glossary
        ]
        hover_key = _normalize_english_word(self._hover_word)
        if (
            preserve_hover
            and self._menu_shown
            and self._word_menu is not None
            and hover_key in self._glossary
        ):
            self._word_menu.set_translation_result(
                self._hover_word,
                self._glossary[hover_key],
                self._lemmas.get(hover_key, self._hover_word),
            )
        self.viewport().update()

    def add_glossary_entry(
        self, word: str, meaning: str, lemma: str | None = None
    ) -> None:
        """添加一次按需查询得到的释义，并将对应词升级为常驻难词高亮。"""
        key = _normalize_english_word(word)
        meaning = meaning.strip()
        if not key or not meaning:
            return
        self._glossary[key] = meaning
        self._lemmas[key] = (lemma or word).strip()
        self._difficult_ranges = [
            (match.start(), match.end())
            for match in _ENGLISH_WORD_RE.finditer(self.toPlainText())
            if _normalize_english_word(match.group()) in self._glossary
        ]
        self.viewport().update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._glossary:
            return

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(color(self._theme.difficult_border), 1))
        painter.setBrush(color(self._theme.difficult_highlight))
        for cursor in self._difficult_word_cursors():
            if (cursor.selectionStart(), cursor.selectionEnd()) == self._highlight_range:
                # 当前悬停词由更亮的独立高亮层绘制，避免两层颜色叠加。
                continue
            rect = self._word_highlight_rect(cursor)
            rect = rect.intersected(self.viewport().rect())
            if not rect.isEmpty():
                painter.drawRoundedRect(rect, 5, 5)

    def _difficult_word_cursors(self):
        """生成当前文本中所有难词位置，供持久圆角高亮绘制。"""
        document_limit = max(self.document().characterCount() - 1, 0)
        for start, end in self._difficult_ranges:
            # 文本替换和 Qt 重绘可能在相邻事件间发生；即使状态更新顺序
            # 被事件循环打断，也绝不把旧文档范围传给 QTextCursor。
            if start < 0 or end <= start or end > document_limit:
                continue
            cursor = QTextCursor(self.document())
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            yield cursor

    def set_interactive(self, enabled: bool) -> None:
        self._interactive = enabled
        if not enabled:
            self._hide_menu()
            self._clear_highlight()

    def reset_hover(self) -> None:
        """重置当前英文词高亮及菜单状态。"""
        self._hide_menu()
        self._clear_highlight()

    def mouseMoveEvent(self, event) -> None:
        if not self._interactive:
            super().mouseMoveEvent(event)
            return

        if event.buttons() & Qt.LeftButton:
            self._hide_menu()
            super().mouseMoveEvent(event)
            return

        global_pos = event.globalPosition().toPoint()
        match = self._word_at_viewport_position(event.position().toPoint())

        # 优先处理同一行的新词，让横向滑动始终即时响应。只有鼠标命中
        # 其他行或空白时，才由向上菜单意图区锁定当前词。
        if self._menu_shown and match is not None:
            _, candidate_start, candidate_end = match
            if (candidate_start, candidate_end) != (
                self._highlight_start(), self._highlight_end()
            ):
                candidate = QTextCursor(self.document())
                candidate.setPosition(candidate_start)
                candidate.setPosition(candidate_end, QTextCursor.KeepAnchor)
                if self._same_visual_line(candidate):
                    self._activate_word(match, candidate)
                    super().mouseMoveEvent(event)
                    return

        # 鼠标从单词向上穿过正文前往菜单时，可能短暂命中上一行单词。
        if self._menu_shown and self._menu_intent_contains(global_pos):
            self._outside_track_ticks = 0
            super().mouseMoveEvent(event)
            return

        if match is None:
            self._clear_hover()
            super().mouseMoveEvent(event)
            return

        word, start, end = match

        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)

        selection_changed = start != self._highlight_start() or end != self._highlight_end()
        if selection_changed:
            self._activate_word(match, cursor)
        elif not self._menu_shown:
            self._show_word_menu()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._menu_shown:
            self._clear_highlight()
        super().leaveEvent(event)

    def _clear_hover(self) -> None:
        self._hover_word = ""
        self._hover_rect = None
        if not self._menu_shown:
            self._clear_highlight()

    def _word_widget_rect(self, cursor) -> QRect:
        start = QTextCursor(cursor)
        start.setPosition(cursor.selectionStart())
        end = QTextCursor(cursor)
        end.setPosition(cursor.selectionEnd())
        return self.cursorRect(start).united(self.cursorRect(end))

    def _word_at_viewport_position(
        self, position: QPoint
    ) -> tuple[str, int, int] | None:
        """返回鼠标下的英文词，正确处理 QTextBrowser 的滚动偏移。"""
        # documentLayout().hitTest() 使用文档坐标，不能直接传入 viewport
        # 坐标；cursorForPosition() 会处理当前滚动条位置及文本内容偏移。
        cursor_position = self.cursorForPosition(position).position()
        text = self.toPlainText()
        for index in (cursor_position, cursor_position - 1):
            match = _english_word_at(text, index)
            if match is None:
                continue
            _, start, end = match
            cursor = QTextCursor(self.document())
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            # cursorForPosition 会吸附到最近字符；矩形校验避免空白区域
            # 或相邻行被误认为单词，从而把菜单锚到屏幕外。
            if self._word_widget_rect(cursor).adjusted(-1, -1, 1, 1).contains(position):
                return match
        return None

    def _word_highlight_rect(self, cursor: QTextCursor) -> QRect:
        """返回不侵入相邻空格的高亮区域。"""
        return self._word_widget_rect(cursor).adjusted(0, 1, -1, -1)

    def _word_global_rect(self, cursor) -> QRect:
        r = self._word_widget_rect(cursor)
        return QRect(self.viewport().mapToGlobal(r.topLeft()), r.size())

    def _same_visual_line(self, cursor: QTextCursor) -> bool:
        """判断候选词是否与当前高亮词位于同一条视觉行。"""
        if not self._hover_rect:
            return False
        candidate_rect = self._word_global_rect(cursor)
        tolerance = max(3, self.fontMetrics().height() // 3)
        return abs(candidate_rect.center().y() - self._hover_rect.center().y()) <= tolerance

    def _activate_word(
        self, match: tuple[str, int, int], cursor: QTextCursor
    ) -> None:
        word, _, _ = match
        self._hover_word = word
        self._hover_rect = self._word_global_rect(cursor)
        self._highlight_word(cursor)
        self._show_word_menu()

    def _highlight_word(self, cursor: QTextCursor) -> None:
        self._clear_highlight()
        rect = self._word_highlight_rect(cursor)
        rect = rect.intersected(self.viewport().rect())
        if rect.isEmpty():
            return
        self._highlight_range = (cursor.selectionStart(), cursor.selectionEnd())
        self._highlight.setGeometry(rect)
        self._highlight.show()
        self._highlight.raise_()
        self._word_highlighted = True

    def _clear_highlight(self) -> None:
        self._highlight.hide()
        self._highlight_range = (-1, -1)
        self._word_highlighted = False

    def _highlight_start(self) -> int:
        return self._highlight_range[0]

    def _highlight_end(self) -> int:
        return self._highlight_range[1]

    def _cancel_hover_for_scroll(self) -> None:
        if self._word_highlighted or self._menu_shown:
            self._hide_menu()
            self._clear_highlight()

    def _show_word_menu(self) -> None:
        if not self._hover_word or not self._word_menu:
            return
        if not self._hover_rect:
            return
        meaning = self._glossary.get(_normalize_english_word(self._hover_word))
        lemma = self._lemmas.get(_normalize_english_word(self._hover_word))
        self._word_menu.set_word(self._hover_word, meaning, lemma)
        self._word_menu.show_near(self._hover_rect)
        self._menu_shown = True
        self._outside_track_ticks = 0
        self._track_timer.start()

    def _menu_intent_contains(self, pos: QPoint) -> bool:
        """判断鼠标是否位于当前单词、菜单或两者之间的向上安全通道。"""
        if not self._hover_rect or not self._word_menu or not self._word_menu.isVisible():
            return False

        # 单词端仅增加很小的容差，避免侵入紧邻单词的横向命中区。
        word_rect = QRect(self._hover_rect).adjusted(-2, -3, 2, 3)
        menu_rect = self._word_menu.frameGeometry().adjusted(-7, -7, 7, 7)
        if word_rect.contains(pos) or menu_rect.contains(pos):
            return True

        # 菜单位于单词上方。通道在单词端较窄、菜单端较宽，既容纳
        # 自然的斜向移动，又不会锁住同一行横向移动到其他单词的操作。
        if menu_rect.bottom() <= word_rect.top():
            corridor = QPolygon(
                [
                    QPoint(menu_rect.left(), menu_rect.bottom()),
                    QPoint(menu_rect.right(), menu_rect.bottom()),
                    QPoint(word_rect.right(), word_rect.top()),
                    QPoint(word_rect.left(), word_rect.top()),
                ]
            )
            return corridor.containsPoint(pos, Qt.OddEvenFill)

        # 屏幕顶边空间不足导致菜单与正文重叠时，两矩形的并集就是安全区。
        return menu_rect.united(word_rect).contains(pos)

    def _track_mouse(self) -> None:
        if not self._menu_shown:
            self._track_timer.stop()
            return
        pos = QCursor.pos()
        if self._menu_intent_contains(pos):
            self._outside_track_ticks = 0
            return
        # 连续三个采样点都在安全区外才关闭，容忍跨窗口移动时偶发的坐标跳点。
        self._outside_track_ticks += 1
        if self._outside_track_ticks >= 3:
            self._hide_menu()

    def _hide_menu(self) -> None:
        self._menu_shown = False
        self._outside_track_ticks = 0
        self._track_timer.stop()
        if self._word_menu:
            self._word_menu.hide()
        self._clear_highlight()
        self._hover_word = ""
        self._hover_rect = None


_ENGLISH_WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*(?:-[A-Za-z]+(?:['’][A-Za-z]+)*)*")


def _normalize_english_word(word: str) -> str:
    return word.casefold().replace("’", "'")


def _english_word_at(text: str, index: int) -> tuple[str, int, int] | None:
    """返回 index 所在的英文词及其范围；非英文字符返回 None。"""
    if index < 0 or index >= len(text):
        return None
    for match in _ENGLISH_WORD_RE.finditer(text):
        before = text[match.start() - 1] if match.start() > 0 else ""
        after = text[match.end()] if match.end() < len(text) else ""
        if (before and (before.isalnum() or before == "_")) or (
            after and (after.isalnum() or after == "_")
        ):
            continue
        if match.start() <= index < match.end():
            return match.group(), match.start(), match.end()
        if match.start() > index:
            break
    return None


def _mouse_left_down() -> bool:
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
