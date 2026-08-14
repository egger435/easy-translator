"""全局热键：使用 Windows API RegisterHotKey 实现系统级快捷键。

在独立线程中运行消息循环，监听 WM_HOTKEY 消息；触发时调用回调。
回调应尽量轻量（如向队列投递事件），耗时操作交给主流程。
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

# ---- Windows 常量 ----
WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

MOD_MAP = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "super": MOD_WIN,
    "cmd": MOD_WIN,
}

VK_MAP = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
}
# F1 - F12（0x70 = F1 ... 0x7B = F12）
for _i in range(1, 13):
    VK_MAP[f"f{_i}"] = 0x6F + _i


def parse_hotkey(hotkey_str: str):
    """解析 'ctrl+alt+t' 为 (modifiers, vk)。非法返回 None。"""
    if not hotkey_str:
        return None
    parts = [p.strip().lower() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        return None
    key = parts[-1]
    modifiers = 0
    for mod in parts[:-1]:
        if mod not in MOD_MAP:
            return None
        modifiers |= MOD_MAP[mod]
    vk = _to_vk(key)
    if vk is None:
        return None
    return modifiers, vk


def _to_vk(key: str):
    """将主键名转为虚拟键码。"""
    if key in VK_MAP:
        return VK_MAP[key]
    if len(key) == 1 and key.isalpha():
        return ord(key.upper())
    if len(key) == 1 and key.isdigit():
        return ord(key)
    return None


class HotkeyManager:
    """在独立线程中注册并监听全局热键。"""

    def __init__(self, callback, hotkey_str: str = "ctrl+alt+t"):
        parsed = parse_hotkey(hotkey_str)
        if parsed is None:
            raise ValueError(f"无法解析热键: {hotkey_str!r}")
        self._modifiers, self._vk = parsed
        self._hotkey_str = hotkey_str
        self._callback = callback
        self._hotkey_id = 1
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._ready = threading.Event()
        self.register_error: str | None = None

    def start(self) -> bool:
        """启动热键监听线程，返回是否注册成功。"""
        if self._thread and self._thread.is_alive():
            return True
        self._stop_event.clear()
        self._ready.clear()
        self.register_error = None
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)
        return self.register_error is None

    def stop(self) -> None:
        """停止监听并释放热键。"""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        if not user32.RegisterHotKey(None, self._hotkey_id, self._modifiers, self._vk):
            self.register_error = (
                f"注册热键失败: {self._hotkey_str}（可能已被其他程序占用）"
            )
            self._ready.set()
            return
        self._ready.set()

        msg = wintypes.MSG()
        try:
            while not self._stop_event.is_set():
                # PM_REMOVE = 1：取出并移除消息
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                        try:
                            self._callback()
                        except Exception as e:
                            print(f"[hotkey] 回调异常: {e}")
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                time.sleep(0.01)
        finally:
            user32.UnregisterHotKey(None, self._hotkey_id)
