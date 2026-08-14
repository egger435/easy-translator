"""单词表管理页面。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.wordbook import WordbookStore
from core.theme import DARK, Theme, color
from core.popup.animation import (
    center_on_cursor_screen,
    show_animated,
    stop_show_animation,
)
from core.popup.base import POPUP_SHADOW_MARGIN, paint_popup_surface


class WordbookWindow(QWidget):
    """简洁的单词表查看与删除窗口。"""

    def __init__(self, store: WordbookStore, theme: Theme | None = None) -> None:
        super().__init__(
            None,
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint,
        )
        self._store = store
        self._theme = theme or DARK
        self._drag_offset: QPoint | None = None
        self._shown_once = False
        self.setWindowTitle("单词表")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(720, 500)
        self.setMinimumSize(520, 340)

        self._title = QLabel("单词表")
        self._title.setStyleSheet(
            f"color: {self._theme.text}; font: 700 20pt 'Segoe UI', 'Microsoft YaHei UI';"
        )
        self._count_label = QLabel()
        self._count_label.setStyleSheet(
            f"""
            QLabel {{
                color: {self._theme.accent_text}; background: {self._theme.accent_soft};
                border: 1px solid {self._theme.accent_border};
                border-radius: 10px; padding: 3px 9px;
                font: 10pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            """
        )

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["单词", "释义", "添加日期"])
        self._table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().hide()
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self._table.setColumnWidth(0, 190)
        self._table.setColumnWidth(2, 124)
        self._table.horizontalHeader().setFixedHeight(44)
        self._table.verticalHeader().setDefaultSectionSize(52)
        self._table.verticalHeader().setMinimumSectionSize(52)
        self._table.horizontalHeader().setSectionsClickable(False)
        self._table.setShowGrid(False)
        self._table.setAlternatingRowColors(True)
        self._table.setFocusPolicy(Qt.NoFocus)
        self._table.setMouseTracking(True)
        self._table.viewport().setAttribute(Qt.WA_Hover, True)
        self._table.setTextElideMode(Qt.ElideRight)
        self._table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._table.setStyleSheet(
            f"""
            QTableWidget {{
                color: {self._theme.text_soft}; background: {self._theme.surface};
                alternate-background-color: {self._theme.surface_alt};
                border: 1px solid {self._theme.border};
                border-radius: 11px;
                selection-background-color: {self._theme.selection};
                selection-color: {self._theme.selection_text};
                font: 11.5pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            QHeaderView::section {{
                color: {self._theme.muted}; background: {self._theme.header}; border: none;
                border-bottom: 1px solid {self._theme.border};
                padding: 0 14px;
                font: 600 10.5pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            QTableWidget::item {{
                padding: 0 14px;
                border: none;
                border-bottom: 1px solid {self._theme.row_border};
            }}
            QTableWidget::item:hover {{ background: {self._theme.accent_soft_hover}; }}
            QTableWidget::item:selected {{
                color: {self._theme.selection_text};
                background: {self._theme.selection};
            }}
            QTableWidget::item:selected:hover {{
                background: {self._theme.accent_soft_pressed};
            }}
            """
        )

        self._delete_button = QPushButton("删除所选")
        self._delete_button.setCursor(Qt.PointingHandCursor)
        self._delete_button.setStyleSheet(
            f"""
            QPushButton {{
                color: {self._theme.danger}; background: {self._theme.danger_soft};
                border: 1px solid {self._theme.danger_border};
                border-radius: 8px; padding: 7px 14px;
                font: 10.5pt 'Segoe UI', 'Microsoft YaHei UI';
            }}
            QPushButton:hover {{
                color: {self._theme.danger_hover};
                background: {self._theme.danger_soft_hover};
                border-color: {self._theme.danger_hover};
            }}
            QPushButton:pressed {{
                color: {self._theme.danger_hover};
                background: {self._theme.danger_soft_pressed};
            }}
            QPushButton:disabled {{
                color: {self._theme.disabled}; background: {self._theme.surface};
                border-color: {self._theme.border};
            }}
            """
        )
        self._delete_button.setEnabled(False)

        self._minimize_button = QPushButton("−")
        self._close_button = QPushButton("✕")
        for button in (self._minimize_button, self._close_button):
            button.setFixedSize(32, 30)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                f"""
                QPushButton {{
                    color: {self._theme.muted}; background: transparent; border: none;
                    border-radius: 7px; font: 14pt 'Segoe UI'; padding: 0;
                }}
                QPushButton:hover {{ color: {self._theme.text}; background: {self._theme.surface_alt}; }}
                QPushButton:pressed {{ background: {self._theme.accent_soft_pressed}; }}
                """
            )
        self._close_button.setStyleSheet(
            self._close_button.styleSheet()
            + f"QPushButton:hover {{ color: white; background: {self._theme.danger}; }}"
            + f"QPushButton:pressed {{ color: white; background: {self._theme.danger_hover}; }}"
        )
        self._minimize_button.setToolTip("最小化")
        self._close_button.setToolTip("关闭")

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.addWidget(self._title)
        title_row.addWidget(self._count_label)
        title_row.addStretch()
        title_row.addWidget(self._minimize_button)
        title_row.addWidget(self._close_button)

        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(self._delete_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            24 + POPUP_SHADOW_MARGIN,
            18 + POPUP_SHADOW_MARGIN,
            24 + POPUP_SHADOW_MARGIN,
            20 + POPUP_SHADOW_MARGIN,
        )
        layout.setSpacing(14)
        layout.addLayout(title_row)
        layout.addWidget(self._table, 1)
        layout.addLayout(bottom)

        self._table.itemSelectionChanged.connect(self._update_actions)
        self._delete_button.clicked.connect(self._delete_selected)
        self._minimize_button.clicked.connect(self.showMinimized)
        self._close_button.clicked.connect(self.close)
        self._store.changed.connect(self.refresh)
        self.refresh()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(painter, self.rect(), self._theme, radius=16)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and event.position().y() <= 72:
            stop_show_animation(self)
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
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
        self.refresh()
        if self.isMinimized():
            self.showNormal()
        if not self._shown_once:
            center_on_cursor_screen(self)
            self._shown_once = True
        show_animated(self, duration=160)
        self.raise_()
        self.activateWindow()

    def refresh(self) -> None:
        entries = self._store.entries()
        self._table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            word_item = QTableWidgetItem(entry["word"])
            word_item.setToolTip(entry["word"])
            word_item.setForeground(QColor(self._theme.accent_text))
            word_item.setFont(QFont("Segoe UI", 12, QFont.DemiBold))
            word_item.setTextAlignment(Qt.AlignCenter)

            meaning = entry["meaning"] or "暂无释义"
            meaning_item = QTableWidgetItem(meaning)
            meaning_item.setToolTip(meaning)
            meaning_item.setTextAlignment(Qt.AlignCenter)
            if not entry["meaning"]:
                meaning_item.setForeground(QColor(self._theme.disabled))

            # 新记录按天保存；旧版 ISO 时间也兼容为仅显示日期。
            added = entry["added_at"].split("T", 1)[0]
            date_item = QTableWidgetItem(added)
            date_item.setForeground(QColor(self._theme.muted))
            date_item.setTextAlignment(Qt.AlignCenter)

            self._table.setItem(row, 0, word_item)
            self._table.setItem(row, 1, meaning_item)
            self._table.setItem(row, 2, date_item)
        self._count_label.setText(f"{len(entries)} 个单词")
        self._update_actions()

    def _update_actions(self) -> None:
        selected_count = len(self._table.selectionModel().selectedRows())
        self._delete_button.setEnabled(bool(selected_count))
        self._delete_button.setText(
            f"删除所选（{selected_count}）" if selected_count else "删除所选"
        )

    def _delete_selected(self) -> None:
        words = [
            self._table.item(index.row(), 0).text()
            for index in self._table.selectionModel().selectedRows()
        ]
        self._store.remove(words)
