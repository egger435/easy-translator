"""运行时资源路径与 Windows 应用标识。"""

from __future__ import annotations

import ctypes
import os
import sys

from PySide6.QtGui import QIcon


WINDOWS_APP_ID = "Egger.EasyTranslator"


def resource_path(*parts: str) -> str:
    """返回源码环境或 PyInstaller 目录式发行包中的资源路径。"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def application_icon() -> QIcon:
    """读取 Easy Translator 的统一应用图标。"""
    return QIcon(resource_path("assets", "EasyTranslator.ico"))


def set_windows_app_id() -> None:
    """避免任务栏沿用 Python/Qt 的默认分组和缓存图标。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            WINDOWS_APP_ID
        )
    except (AttributeError, OSError):
        pass
