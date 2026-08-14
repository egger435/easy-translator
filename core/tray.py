"""Qt 系统托盘：打开主要页面和退出程序。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QMenu, QSystemTrayIcon
from core.resources import application_icon
from core.theme import DARK, Theme


def create_tray_icon(
    open_wordbook,
    open_settings,
    open_about,
    quit_application,
    theme: Theme | None = None,
) -> QSystemTrayIcon:
    theme = theme or DARK
    tray = QSystemTrayIcon(_make_icon(theme))
    tray.setToolTip("Easy Translator")
    menu = QMenu()
    menu_shadow = QGraphicsDropShadowEffect(menu)
    menu_shadow.setBlurRadius(22)
    menu_shadow.setOffset(0, 4)
    shadow_color = QColor(*theme.shadow)
    shadow_color.setAlpha(max(shadow_color.alpha(), 90))
    menu_shadow.setColor(shadow_color)
    menu.setGraphicsEffect(menu_shadow)
    wordbook_action = QAction("单词表", menu)
    settings_action = QAction("设置", menu)
    about_action = QAction("关于", menu)
    quit_action = QAction("退出", menu)
    wordbook_action.triggered.connect(open_wordbook)
    settings_action.triggered.connect(open_settings)
    about_action.triggered.connect(open_about)
    quit_action.triggered.connect(quit_application)
    menu.addAction(wordbook_action)
    menu.addAction(settings_action)
    menu.addAction(about_action)
    menu.addSeparator()
    menu.addAction(quit_action)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: open_wordbook()
        if reason == QSystemTrayIcon.DoubleClick
        else None
    )
    tray._menu = menu
    tray._wordbook_action = wordbook_action
    tray._settings_action = settings_action
    tray._about_action = about_action
    tray._quit_action = quit_action
    tray.show()
    return tray


def _make_icon(theme: Theme) -> QIcon:
    icon = application_icon()
    if not icon.isNull():
        return icon

    # 资源缺失时保留一个可识别的后备图标，便于源码调试。
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(theme.accent))
    painter.drawRoundedRect(5, 5, 54, 54, 14, 14)
    painter.setFont(QFont("Segoe UI", 28, QFont.Bold))
    painter.setPen(QColor("white"))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "E")
    painter.end()
    return QIcon(pixmap)
