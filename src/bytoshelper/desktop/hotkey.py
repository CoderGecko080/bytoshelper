"""Global Stop hotkey. Ctrl+Alt+X on Windows. No-op elsewhere."""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable

# RegisterHotKey modifiers and the virtual-key code for X.
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
VK_X = 0x58
WM_HOTKEY = 0x0312
PM_REMOVE = 0x0001


class GlobalStopHotkey:
    """Register Ctrl+Alt+X. `start` returns False when the platform cannot do it."""

    def __init__(self, callback: Callable[[], None]) -> None:
        self._callback = callback
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        if self._thread is not None:
            return True
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="bytos-stop-hotkey", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        registered = user32.RegisterHotKey(None, 1, MOD_ALT | MOD_CONTROL, VK_X)
        if not registered:
            self._running = False
            return
        message = wintypes.MSG()
        try:
            while self._running:
                while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_REMOVE):
                    if message.message == WM_HOTKEY:
                        try:
                            self._callback()
                        except Exception:  # noqa: BLE001
                            pass
                time.sleep(0.05)
        finally:
            user32.UnregisterHotKey(None, 1)
