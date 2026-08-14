"""应用级深浅主题与公共调色板。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Theme:
    name: str
    window: tuple[int, int, int, int]
    menu: tuple[int, int, int, int]
    shadow: tuple[int, int, int, int]
    border: tuple[int, int, int, int]
    text: str
    text_soft: str
    muted: str
    disabled: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_text: str
    accent_soft: str
    accent_soft_hover: str
    accent_soft_pressed: str
    accent_border: str
    surface: str
    surface_alt: str
    secondary_button: str
    secondary_button_hover: str
    secondary_button_text: str
    secondary_button_border: str
    header: str
    row_border: str
    selection: str
    selection_text: str
    scrollbar: str
    scrollbar_hover: str
    danger: str
    danger_hover: str
    danger_soft: str
    danger_soft_hover: str
    danger_soft_pressed: str
    danger_border: str
    success: str
    warning: str
    highlight: tuple[int, int, int, int]
    highlight_border: tuple[int, int, int, int]
    difficult_highlight: tuple[int, int, int, int]
    difficult_border: tuple[int, int, int, int]


DARK = Theme(
    name="dark",
    window=(24, 28, 36, 252),
    menu=(29, 34, 43, 252),
    shadow=(0, 0, 0, 48),
    border=(255, 255, 255, 42),
    text="#f3f6fa",
    text_soft="#e7ebf2",
    muted="#8996a9",
    disabled="#657184",
    accent="#4b8fd8",
    accent_hover="#579de7",
    accent_pressed="#3978bd",
    accent_text="#9bc8fa",
    accent_soft="#263b52",
    accent_soft_hover="#315677",
    accent_soft_pressed="#3b6d98",
    accent_border="#527ba6",
    surface="#232933",
    surface_alt="#1d232c",
    secondary_button="#29313c",
    secondary_button_hover="#34495f",
    secondary_button_text="#e7ebf2",
    secondary_button_border="#4b5665",
    header="#202735",
    row_border="#303845",
    selection="#356fa8",
    selection_text="#ffffff",
    scrollbar="#566271",
    scrollbar_hover="#7090b5",
    danger="#e6a4a4",
    danger_hover="#ffc0c0",
    danger_soft="#35252a",
    danger_soft_hover="#4b2a31",
    danger_soft_pressed="#60313b",
    danger_border="#6f3e46",
    success="#78c79a",
    warning="#f0c27b",
    highlight=(69, 145, 232, 118),
    highlight_border=(116, 190, 255, 170),
    difficult_highlight=(61, 132, 214, 74),
    difficult_border=(103, 174, 255, 112),
)


LIGHT = Theme(
    name="light",
    window=(226, 229, 233, 255),
    menu=(218, 222, 227, 255),
    shadow=(45, 52, 61, 48),
    border=(112, 122, 134, 92),
    text="#30363e",
    text_soft="#424a54",
    muted="#697586",
    disabled="#5f6974",
    accent="#6f91ad",
    accent_hover="#627f97",
    accent_pressed="#556f84",
    accent_text="#4e718d",
    accent_soft="#d2dce5",
    accent_soft_hover="#c5d3df",
    accent_soft_pressed="#b9cad8",
    accent_border="#93aabd",
    surface="#d6dade",
    surface_alt="#cdd2d7",
    secondary_button="#bcc3ca",
    secondary_button_hover="#adb6bf",
    secondary_button_text="#252c34",
    secondary_button_border="#828d98",
    header="#c8cdd3",
    row_border="#b9c0c8",
    selection="#aec5d6",
    selection_text="#ffffff",
    scrollbar="#aab2bb",
    scrollbar_hover="#8996a3",
    danger="#a45d64",
    danger_hover="#88474e",
    danger_soft="#ddd0d2",
    danger_soft_hover="#d3b8bc",
    danger_soft_pressed="#c59fa4",
    danger_border="#bc9297",
    success="#477d5e",
    warning="#8b692f",
    highlight=(125, 157, 181, 104),
    highlight_border=(79, 117, 146, 120),
    difficult_highlight=(137, 164, 184, 66),
    difficult_border=(86, 123, 151, 92),
)


def get_theme(name: str | None) -> Theme:
    return LIGHT if str(name).strip().casefold() == "light" else DARK


def color(value: tuple[int, int, int, int]) -> QColor:
    return QColor(*value)


def apply_application_theme(app: QApplication, theme: Theme) -> None:
    """覆盖 Qt 原生浮层控件；业务窗口仍使用各自的精细样式。"""
    palette = QPalette()
    palette.setColor(QPalette.Window, color(theme.window))
    palette.setColor(QPalette.WindowText, QColor(theme.text))
    palette.setColor(QPalette.Base, QColor(theme.surface))
    palette.setColor(QPalette.AlternateBase, QColor(theme.surface_alt))
    palette.setColor(QPalette.ToolTipBase, QColor(theme.header))
    palette.setColor(QPalette.ToolTipText, QColor(theme.text))
    palette.setColor(QPalette.Text, QColor(theme.text))
    palette.setColor(QPalette.Button, QColor(theme.surface_alt))
    palette.setColor(QPalette.ButtonText, QColor(theme.text))
    palette.setColor(QPalette.Highlight, QColor(theme.selection))
    palette.setColor(QPalette.HighlightedText, QColor(theme.selection_text))
    palette.setColor(QPalette.PlaceholderText, QColor(theme.muted))
    app.setPalette(palette)
    app.setStyleSheet(
        f"""
        QToolTip {{
            color: {theme.text}; background: {theme.header};
            border: 1px solid {theme.accent_border}; border-radius: 5px;
            padding: 4px 7px;
        }}
        QMenu {{
            color: {theme.text}; background: {theme.header};
            border: 1px solid {theme.accent_border}; border-radius: 8px;
            padding: 6px;
            font: 10.5pt 'Segoe UI', 'Microsoft YaHei UI';
        }}
        QMenu::item {{ padding: 7px 28px 7px 12px; border-radius: 5px; }}
        QMenu::item:selected {{ background: {theme.accent_soft_hover}; }}
        QMenu::separator {{ height: 1px; background: {theme.row_border}; margin: 5px 8px; }}
        """
    )
