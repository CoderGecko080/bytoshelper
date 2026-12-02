"""Cooperative stop flag shared by the hotkey, the Stop button, and the loop."""

from __future__ import annotations

import threading


class StopController:
    def __init__(self) -> None:
        self._event = threading.Event()

    def request_stop(self) -> None:
        self._event.set()

    def reset(self) -> None:
        self._event.clear()

    def is_stopped(self) -> bool:
        return self._event.is_set()
