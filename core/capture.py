"""选中文本捕获：剪贴板法。

流程：备份剪贴板 → 等待修饰键释放 → 模拟 Ctrl+C → 读取文本 → 恢复剪贴板。
M1 阶段仅备份/恢复文本格式；富文本/图片备份在 M5 完善。
"""

from __future__ import annotations

import ctypes
import time

import pyperclip

_MODIFIER_VKS = (0x11, 0x12, 0x10, 0x5B, 0x5C)  # Ctrl, Alt, Shift, Win(L), Win(R)


def get_selected_text(copy_delay: float = 0.1) -> str:
    """捕获当前选中文本，返回字符串（未选中时为空字符串）。"""
    backup = _backup_clipboard()
    try:
        _wait_modifiers_released()
        _clear_clipboard()  # 清空，用于区分"无选中文本"与"剪贴板旧内容"
        _send_ctrl_c()
        time.sleep(copy_delay)
        try:
            text = pyperclip.paste()
        except Exception:
            text = ""
        return text or ""
    except Exception as e:
        print(f"[capture] 捕获失败: {e}")
        return ""
    finally:
        _restore_clipboard(backup)


def _backup_clipboard():
    """备份剪贴板文本，返回原文本（无文本时返回 None）。"""
    try:
        return pyperclip.paste()
    except Exception:
        return None


def _restore_clipboard(backup) -> None:
    """恢复剪贴板文本。"""
    if backup is None:
        return
    try:
        pyperclip.copy(backup)
    except Exception as e:
        print(f"[capture] 恢复剪贴板失败: {e}")


def _wait_modifiers_released(timeout: float = 0.5) -> None:
    """等待修饰键释放，避免热键的 Ctrl/Alt 干扰模拟 Ctrl+C。"""
    user32 = ctypes.windll.user32
    end = time.time() + timeout
    while time.time() < end:
        if all(not (user32.GetAsyncKeyState(vk) & 0x8000) for vk in _MODIFIER_VKS):
            return
        time.sleep(0.02)


def _clear_clipboard() -> None:
    """清空剪贴板所有内容（用于区分有无选中文本）。"""
    user32 = ctypes.windll.user32
    if user32.OpenClipboard(None):
        try:
            user32.EmptyClipboard()
        finally:
            user32.CloseClipboard()


def _send_ctrl_c() -> None:
    """模拟 Ctrl+C 按键。"""
    user32 = ctypes.windll.user32
    VK_CONTROL = 0x11
    VK_C = 0x43
    KEYEVENTF_KEYUP = 0x0002
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(VK_C, 0, 0, 0)
    user32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
