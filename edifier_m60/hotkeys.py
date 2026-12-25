"""Global Windows hotkeys via RegisterHotKey + QAbstractNativeEventFilter."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000

VK_UP = 0x26
VK_DOWN = 0x28
VK_M = 0x4D
VK_1 = 0x31
VK_2 = 0x32
VK_3 = 0x33

HOTKEY_DEFS: dict[int, tuple[int, int, str]] = {
    1: (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_UP, "vol_up"),
    2: (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_DOWN, "vol_down"),
    3: (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_M, "vol_mute"),
    4: (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_1, "input_bt"),
    5: (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_2, "input_usb"),
    6: (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_3, "input_aux"),
}

HOTKEY_DESCRIPTIONS: list[tuple[str, str]] = [
    ("Ctrl + Alt + Up", "Speaker hardware volume +1"),
    ("Ctrl + Alt + Down", "Speaker hardware volume −1"),
    ("Ctrl + Alt + M", "Toggle speaker mute"),
    ("Ctrl + Alt + 1", "Switch input to Bluetooth"),
    ("Ctrl + Alt + 2", "Switch input to USB-C"),
    ("Ctrl + Alt + 3", "Switch input to AUX"),
]


class _HotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey: Callable[[int], None]) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        if sys.platform != "win32":
            return False, 0
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._on_hotkey(int(msg.wParam))
                    return True, 0
            except Exception:
                return False, 0
        return False, 0


class GlobalHotkeyManager(QObject):
    triggered = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._filter = _HotkeyEventFilter(self._handle_hotkey)
        self._installed = False
        self._registered_ids: set[int] = set()

    def _handle_hotkey(self, hotkey_id: int) -> None:
        entry = HOTKEY_DEFS.get(hotkey_id)
        if entry:
            self.triggered.emit(entry[2])

    def register_all(self, app) -> list[str]:
        if sys.platform != "win32":
            return []
        if not self._installed:
            app.installNativeEventFilter(self._filter)
            self._installed = True
        self.unregister_all()
        user32 = ctypes.windll.user32
        failed: list[str] = []
        for hk_id, (mods, vk, action) in HOTKEY_DEFS.items():
            ok = user32.RegisterHotKey(None, hk_id, mods, vk)
            if ok:
                self._registered_ids.add(hk_id)
            else:
                failed.append(action)
        return failed

    def unregister_all(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        for hk_id in list(self._registered_ids):
            try:
                user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass
        self._registered_ids.clear()

    def shutdown(self, app) -> None:
        self.unregister_all()
        if self._installed:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
            self._installed = False
