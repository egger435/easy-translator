"""简约配置编辑窗口。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen, QPolygon
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core import config
from core.hotkey import parse_hotkey
from core.popup.animation import (
    center_on_cursor_screen,
    show_animated,
    stop_show_animation,
)
from core.popup.base import POPUP_SHADOW_MARGIN, paint_popup_surface
from core.theme import DARK, Theme, color


class ThemeComboBox(QComboBox):
    """使用主题色绘制箭头，避免浅色模式沿用白色系统箭头。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self._arrow_color = theme.text

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        center_y = self.height() // 2
        right = self.width() - 15
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self._arrow_color))
        painter.drawPolygon(
            QPolygon(
                [
                    QPoint(right - 5, center_y - 2),
                    QPoint(right + 5, center_y - 2),
                    QPoint(right, center_y + 3),
                ]
            )
        )


class ThemeSpinBox(QSpinBox):
    """自行绘制上下箭头，同时保留 QSpinBox 原有点击行为。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self._arrow_color = theme.text

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        center_x = self.width() - 14
        upper_y = self.height() // 4
        lower_y = self.height() * 3 // 4
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self._arrow_color))
        painter.drawPolygon(
            QPolygon(
                [
                    QPoint(center_x - 4, upper_y + 2),
                    QPoint(center_x + 4, upper_y + 2),
                    QPoint(center_x, upper_y - 2),
                ]
            )
        )
        painter.drawPolygon(
            QPolygon(
                [
                    QPoint(center_x - 4, lower_y - 2),
                    QPoint(center_x + 4, lower_y - 2),
                    QPoint(center_x, lower_y + 2),
                ]
            )
        )


class SettingsWindow(QWidget):
    """读取并保存 config.json 的无边框设置页。"""

    restart_requested = Signal()

    def __init__(
        self, theme: Theme | None = None, config_path: str | None = None
    ) -> None:
        super().__init__(
            None,
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self._theme = theme or DARK
        self._config_path = config_path
        self._drag_offset: QPoint | None = None
        self._shown_once = False
        self._cfg: dict = {}
        self.setWindowTitle("设置")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(520, 510)

        title = QLabel("设置")
        title.setObjectName("settingsTitle")
        close_button = QPushButton("✕")
        close_button.setObjectName("settingsClose")
        close_button.setFixedSize(32, 30)
        close_button.setCursor(Qt.PointingHandCursor)

        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch()
        top.addWidget(close_button)

        self._theme_box = ThemeComboBox(self._theme)
        self._theme_box.setObjectName("settingsTheme")
        self._theme_box.addItems(["dark", "light"])
        self._hotkey = QLineEdit()
        self._base_url = QLineEdit()
        self._api_key = QLineEdit()
        self._api_key.setEchoMode(QLineEdit.Password)
        self._model = QLineEdit()
        self._timeout = ThemeSpinBox(self._theme)
        self._timeout.setRange(1, 300)
        self._auto_start = QPushButton()
        self._auto_start.setObjectName("settingsToggle")
        self._auto_start.setCheckable(True)
        self._auto_start.setFixedSize(76, 32)
        self._auto_start.setCursor(Qt.PointingHandCursor)
        self._auto_start.toggled.connect(self._update_auto_start_text)
        self._startup_review = QPushButton()
        self._startup_review.setObjectName("settingsToggle")
        self._startup_review.setCheckable(True)
        self._startup_review.setFixedSize(76, 32)
        self._startup_review.setCursor(Qt.PointingHandCursor)
        self._startup_review.toggled.connect(self._update_startup_review_text)
        self._auto_difficult_words = QPushButton()
        self._auto_difficult_words.setObjectName("settingsToggle")
        self._auto_difficult_words.setCheckable(True)
        self._auto_difficult_words.setFixedSize(76, 32)
        self._auto_difficult_words.setCursor(Qt.PointingHandCursor)
        self._auto_difficult_words.toggled.connect(
            self._update_auto_difficult_words_text
        )

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.addRow(self._label("主题"), self._theme_box)
        form.addRow(self._label("热键"), self._hotkey)
        form.addRow(self._label("API 地址"), self._base_url)
        form.addRow(self._label("API Key"), self._api_key)
        form.addRow(self._label("模型"), self._model)
        form.addRow(self._label("超时"), self._timeout)
        form.addRow(self._label("自启动"), self._auto_start)
        form.addRow(self._label("开机自测"), self._startup_review)
        form.addRow(self._label("自动难词"), self._auto_difficult_words)

        self._status = QLabel()
        self._status.setObjectName("settingsStatus")
        self._status.setAlignment(Qt.AlignVCenter)

        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("settingsCancel")
        save_button = QPushButton("保存")
        save_button.setObjectName("settingsSave")
        for button in (cancel_button, save_button):
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(78, 34)

        actions = QHBoxLayout()
        actions.addWidget(self._status, 1)
        actions.addWidget(cancel_button)
        actions.addWidget(save_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            24 + POPUP_SHADOW_MARGIN,
            18 + POPUP_SHADOW_MARGIN,
            24 + POPUP_SHADOW_MARGIN,
            20 + POPUP_SHADOW_MARGIN,
        )
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addLayout(form, 1)
        layout.addLayout(actions)

        self.setStyleSheet(self._style_sheet())
        close_button.clicked.connect(self.close)
        cancel_button.clicked.connect(self.close)
        save_button.clicked.connect(self._save)
        self._load_fields()

    def _label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("settingsFieldLabel")
        return label

    def _style_sheet(self) -> str:
        theme = self._theme
        border = f"rgba{theme.border}"
        if theme.name == "light":
            close_background = theme.secondary_button
            close_border = theme.secondary_button_border
            primary_text = "#202a33"
        else:
            close_background = "transparent"
            close_border = "transparent"
            primary_text = theme.selection_text
        return f"""
        QLabel#settingsTitle {{
            color:{theme.text}; font:700 18pt 'Segoe UI','Microsoft YaHei UI';
        }}
        QLabel#settingsFieldLabel {{
            color:{theme.muted}; font:10pt 'Segoe UI','Microsoft YaHei UI';
        }}
        QLabel#settingsStatus {{
            color:{theme.accent_text}; font:9.5pt 'Segoe UI','Microsoft YaHei UI';
        }}
        QLineEdit, QSpinBox, QComboBox {{
            color:{theme.text}; background-color:{theme.surface};
            border:1px solid {border}; border-radius:8px;
            padding:7px 10px; font:10.5pt 'Segoe UI','Microsoft YaHei UI';
        }}
        QLineEdit, QSpinBox {{
            selection-background-color:{theme.selection};
            selection-color:{theme.selection_text};
        }}
        QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
            color:{theme.text}; border-color:{theme.accent_border};
            background-color:{theme.surface_alt};
        }}
        QComboBox#settingsTheme {{
            color:{theme.text}; background-color:{theme.surface};
        }}
        QComboBox#settingsTheme QAbstractItemView {{
            color:{theme.text}; background-color:{theme.surface};
            border:1px solid {theme.secondary_button_border};
            selection-color:{theme.text};
            selection-background-color:{theme.accent_soft_hover};
            outline:0; padding:4px;
        }}
        QComboBox#settingsTheme::drop-down {{
            background-color:{theme.surface_alt};
            border-left:1px solid {theme.secondary_button_border};
            border-top-right-radius:7px; border-bottom-right-radius:7px;
            width:30px;
        }}
        QComboBox#settingsTheme::down-arrow {{ image:none; width:0; height:0; }}
        QSpinBox::up-button {{
            subcontrol-origin:border; subcontrol-position:top right;
            background-color:{theme.surface_alt};
            border-left:1px solid {theme.secondary_button_border};
            border-bottom:1px solid {theme.secondary_button_border};
            border-top-right-radius:7px; width:28px;
        }}
        QSpinBox::down-button {{
            subcontrol-origin:border; subcontrol-position:bottom right;
            background-color:{theme.surface_alt};
            border-left:1px solid {theme.secondary_button_border};
            border-bottom-right-radius:7px; width:28px;
        }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
            background-color:{theme.accent_soft_hover};
        }}
        QSpinBox::up-arrow, QSpinBox::down-arrow {{ image:none; width:0; height:0; }}
        QPushButton#settingsClose {{
            color:{theme.text}; background-color:{close_background};
            border:1px solid {close_border};
            border-radius:7px; font:13pt 'Segoe UI'; padding:0;
        }}
        QPushButton#settingsClose:hover {{
            color:#ffffff; background-color:{theme.danger}; border-color:{theme.danger};
        }}
        QPushButton#settingsClose:pressed {{ background-color:{theme.danger_hover}; }}
        QPushButton#settingsCancel {{
            color:{theme.text}; background-color:{theme.secondary_button};
            border:1px solid {theme.secondary_button_border}; border-radius:8px;
            font:600 10pt 'Microsoft YaHei UI';
        }}
        QPushButton#settingsCancel:hover {{
            color:{theme.text}; background-color:{theme.secondary_button_hover};
            border-color:{theme.accent_border};
        }}
        QPushButton#settingsCancel:pressed {{ background-color:{theme.accent_soft_pressed}; }}
        QPushButton#settingsSave {{
            color:{primary_text}; background-color:{theme.accent};
            border:1px solid {theme.accent_border}; border-radius:8px;
            font:600 10pt 'Microsoft YaHei UI';
        }}
        QPushButton#settingsSave:hover {{
            color:{primary_text}; background-color:{theme.accent_hover};
            border-color:{theme.secondary_button_border};
        }}
        QPushButton#settingsSave:pressed {{ background-color:{theme.accent_pressed}; }}
        QPushButton#settingsToggle {{
            color:{theme.text}; background-color:{theme.secondary_button};
            border:1px solid {theme.secondary_button_border}; border-radius:8px;
            font:600 10pt 'Microsoft YaHei UI';
        }}
        QPushButton#settingsToggle:hover {{
            background-color:{theme.secondary_button_hover};
            border-color:{theme.accent_border};
        }}
        QPushButton#settingsToggle:checked {{
            color:{primary_text}; background-color:{theme.accent};
            border-color:{theme.accent_border};
        }}
        QPushButton#settingsToggle:checked:hover {{
            background-color:{theme.accent_hover};
        }}
        """

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_popup_surface(painter, self.rect(), self._theme, radius=15)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and event.position().y() <= 58:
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
        self._load_fields()
        if not self._shown_once:
            center_on_cursor_screen(self)
            self._shown_once = True
        show_animated(self, duration=160)
        self.raise_()
        self.activateWindow()

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def _update_startup_review_text(self, enabled: bool) -> None:
        self._startup_review.setText("开启" if enabled else "关闭")

    def _update_auto_start_text(self, enabled: bool) -> None:
        self._auto_start.setText("开启" if enabled else "关闭")

    def _update_auto_difficult_words_text(self, enabled: bool) -> None:
        self._auto_difficult_words.setText("开启" if enabled else "关闭")

    def _load_fields(self) -> None:
        self._cfg, _ = config.validate(config.load(self._config_path))
        api = self._cfg["api"]
        self._theme_box.setCurrentText(self._cfg["theme"])
        self._hotkey.setText(self._cfg["hotkey"])
        self._base_url.setText(api["base_url"])
        self._api_key.setText(api["api_key"])
        self._model.setText(api["model"])
        self._timeout.setValue(int(api["timeout"]))
        self._auto_start.setChecked(self._cfg["auto_start"])
        self._update_auto_start_text(self._auto_start.isChecked())
        self._startup_review.setChecked(self._cfg["startup_review"])
        self._update_startup_review_text(self._startup_review.isChecked())
        auto_difficult_words = self._cfg["translation"][
            "auto_difficult_words"
        ]
        self._auto_difficult_words.setChecked(auto_difficult_words)
        self._update_auto_difficult_words_text(auto_difficult_words)
        self._status.clear()

    def _save(self) -> None:
        if parse_hotkey(self._hotkey.text().strip()) is None:
            self._status.setText("热键格式无效")
            return
        if not self._base_url.text().strip().startswith(("http://", "https://")):
            self._status.setText("API 地址无效")
            return
        if not self._model.text().strip():
            self._status.setText("请填写模型")
            return
        cfg = dict(self._cfg)
        cfg.pop("popup", None)
        cfg["theme"] = self._theme_box.currentText()
        cfg["hotkey"] = self._hotkey.text().strip()
        cfg["auto_start"] = self._auto_start.isChecked()
        cfg["startup_review"] = self._startup_review.isChecked()
        translation_cfg = dict(cfg["translation"])
        translation_cfg["auto_difficult_words"] = (
            self._auto_difficult_words.isChecked()
        )
        cfg["translation"] = translation_cfg
        cfg["api"] = {
            "base_url": self._base_url.text().strip(),
            "api_key": self._api_key.text().strip(),
            "model": self._model.text().strip(),
            "timeout": self._timeout.value(),
        }
        cfg, _ = config.validate(cfg)
        if config.save(cfg, self._config_path):
            self._cfg = cfg
            self._status.setText("已保存 · 正在应用")
            self.restart_requested.emit()
        else:
            self._status.setText("保存失败")
