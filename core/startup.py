"""Windows 当前用户登录自启动注册。"""

from __future__ import annotations

import os
import subprocess
import sys


APP_NAME = "EasyTranslator"
LEGACY_APP_NAMES = ("EggerTranslator",)
AUTO_START_ARGUMENT = "--auto-start"
STARTUP_ARGUMENT = "--startup-review"
RESTART_ARGUMENT = "--restart"


def startup_command(review_enabled: bool = True) -> str:
    """返回注册表 Run 项使用的安全带引号命令。"""
    if getattr(sys, "frozen", False):
        parts = [sys.executable]
    else:
        python = sys.executable
        pythonw = os.path.join(os.path.dirname(python), "pythonw.exe")
        if os.path.exists(pythonw):
            python = pythonw
        main_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py"
        )
        parts = [python, main_path]
    parts.append(AUTO_START_ARGUMENT)
    if review_enabled:
        parts.append(STARTUP_ARGUMENT)
    return subprocess.list2cmdline(parts)


def configure_startup(enabled: bool, review_enabled: bool = True) -> bool:
    """按配置写入或删除 HKCU Run；无需管理员权限。"""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE
        ) as key:
            # 清理旧名称，避免软件改名后存在两个启动项。
            for name in (*LEGACY_APP_NAMES, APP_NAME):
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
            if enabled:
                winreg.SetValueEx(
                    key, APP_NAME, 0, winreg.REG_SZ, startup_command(review_enabled)
                )
        return True
    except OSError as error:
        action = "设置" if enabled else "关闭"
        print(f"[startup] {action}开机自启动失败：{error}")
        return False
