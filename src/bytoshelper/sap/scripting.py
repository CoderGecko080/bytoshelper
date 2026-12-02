"""SAP GUI Scripting adapter.

On Windows, with SAP GUI installed and scripting enabled (SAP GUI options and
the `sapgui/user_scripting` parameter), `WindowsSapConnector` drives the first
session through the Scripting API. Everywhere else the connector reports that
scripting is unavailable and the agent falls back to UI Automation.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Any, Protocol

from bytoshelper.errors import ToolError
from bytoshelper.sap.recognize import classify_status_bar, is_password_field

# Common virtual keys. The toolbar Save button is usually wnd[0]/tbar[0]/btn[11],
# which is a press, not a vkey.
VKEYS = {
    0: "Enter",
    2: "F2",
    3: "F3 back",
    4: "F4 value help",
    5: "F5",
    6: "F6",
    7: "F7",
    8: "F8 execute",
    11: "Shift+F1",
    12: "F12 cancel",
}


class SapConnector(Protocol):
    def available(self) -> tuple[bool, str]:
        """Return whether a session can be scripted, and a short reason."""

    def snapshot(self) -> dict[str, Any]:
        """Session info, status bar, and a short field list."""

    def start_transaction(self, tcode: str) -> None:
        ...

    def set_field(self, field_id: str, value: str) -> None:
        ...

    def press(self, field_id: str) -> None:
        ...

    def send_vkey(self, vkey: int) -> None:
        ...


@dataclass
class MemorySapSession:
    """In-memory session used by tests and the demonstration connector."""

    transaction: str = "SESSION_MANAGER"
    status_text: str = ""
    status_type: str = ""
    system: str = "DEV"
    client: str = "100"
    user: str = "TESTER"
    fields: dict[str, str] = field(default_factory=dict)
    pressed: list[str] = field(default_factory=list)
    vkeys: list[int] = field(default_factory=list)
    transactions_started: list[str] = field(default_factory=list)


class MemorySapConnector:
    def __init__(self, session: MemorySapSession | None = None, reason: str = "ok") -> None:
        self.session = session or MemorySapSession()
        self.reason = reason
        self._available = True

    def set_available(self, available: bool, reason: str) -> None:
        self._available = available
        self.reason = reason

    def available(self) -> tuple[bool, str]:
        if not self._available:
            return False, self.reason
        return True, self.reason

    def snapshot(self) -> dict[str, Any]:
        status = classify_status_bar(self.session.status_text, self.session.status_type)
        return {
            "transaction": self.session.transaction,
            "system": self.session.system,
            "client": self.session.client,
            "user": self.session.user,
            "status_type": status.type_code,
            "status_text": status.text,
            "fields": dict(list(self.session.fields.items())[:40]),
        }

    def start_transaction(self, tcode: str) -> None:
        self.session.transactions_started.append(tcode)
        self.session.transaction = tcode.upper()

    def set_field(self, field_id: str, value: str) -> None:
        self.session.fields[field_id] = value

    def press(self, field_id: str) -> None:
        self.session.pressed.append(field_id)

    def send_vkey(self, vkey: int) -> None:
        self.session.vkeys.append(vkey)


class UnavailableSapConnector:
    def __init__(self, reason: str) -> None:
        self.reason = reason

    def available(self) -> tuple[bool, str]:
        return False, self.reason

    def snapshot(self) -> dict[str, Any]:
        raise ToolError(self.reason)

    def start_transaction(self, tcode: str) -> None:
        raise ToolError(self.reason)

    def set_field(self, field_id: str, value: str) -> None:
        raise ToolError(self.reason)

    def press(self, field_id: str) -> None:
        raise ToolError(self.reason)

    def send_vkey(self, vkey: int) -> None:
        raise ToolError(self.reason)


class WindowsSapConnector:
    """COM adapter. Imported win32com only when a method runs on Windows."""

    def available(self) -> tuple[bool, str]:
        if sys.platform != "win32":
            return False, "SAP GUI Scripting is only available on Windows."
        try:
            self._session()
        except ToolError as exc:
            return False, str(exc)
        except Exception as exc:  # noqa: BLE001
            return False, f"SAP GUI Scripting is not available ({exc.__class__.__name__})."
        return True, "SAP GUI Scripting is connected."

    def snapshot(self) -> dict[str, Any]:
        session = self._session()
        info = session.Info
        status = session.FindById("wnd[0]/sbar")
        message_type = str(getattr(status, "MessageType", "") or "")
        message_text = str(getattr(status, "Text", "") or "")
        parsed = classify_status_bar(message_text, message_type)
        return {
            "transaction": str(getattr(info, "Transaction", "") or ""),
            "system": str(getattr(info, "SystemName", "") or ""),
            "client": str(getattr(info, "Client", "") or ""),
            "user": str(getattr(info, "User", "") or ""),
            "program": str(getattr(info, "Program", "") or ""),
            "screen": str(getattr(info, "ScreenNumber", "") or ""),
            "status_type": parsed.type_code,
            "status_text": parsed.text,
            "window_title": _window_title(session),
        }

    def start_transaction(self, tcode: str) -> None:
        _validate_tcode(tcode)
        self._session().StartTransaction(tcode)

    def set_field(self, field_id: str, value: str) -> None:
        _validate_field_id(field_id)
        if is_password_field(field_id):
            raise ToolError("Bytos Helper does not type passwords. Enter the password yourself.")
        control = self._session().FindById(field_id)
        control.Text = value

    def press(self, field_id: str) -> None:
        _validate_field_id(field_id)
        self._session().FindById(field_id).Press()

    def send_vkey(self, vkey: int) -> None:
        if vkey < 0 or vkey > 99:
            raise ToolError("SAP vkey must be between 0 and 99.")
        self._session().FindById("wnd[0]").SendVKey(int(vkey))

    def _session(self) -> Any:
        if sys.platform != "win32":
            raise ToolError("SAP GUI Scripting is only available on Windows.")
        try:
            import win32com.client  # type: ignore
        except ImportError as exc:
            raise ToolError("pywin32 is not installed, so SAP GUI Scripting cannot run.") from exc
        try:
            sap_gui = win32com.client.GetObject("SAPGUI")
            engine = sap_gui.GetScriptingEngine
        except Exception as exc:  # noqa: BLE001
            raise ToolError(
                "SAP GUI Scripting is not available. Enable it in SAP GUI options and "
                "set the system parameter sapgui/user_scripting, then open a session."
            ) from exc
        try:
            if engine.Children.Count < 1:
                raise ToolError("SAP GUI is running but there is no connection.")
            connection = engine.Children(0)
            if connection.Children.Count < 1:
                raise ToolError("SAP GUI has no session. Log on first. Bytos Helper will not type the password.")
            return connection.Children(0)
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not attach to the SAP GUI session ({exc.__class__.__name__}).") from exc


def default_sap_connector() -> SapConnector:
    if sys.platform != "win32":
        return UnavailableSapConnector("SAP GUI Scripting is only available on Windows.")
    return WindowsSapConnector()


def _window_title(session: Any) -> str:
    try:
        return str(session.FindById("wnd[0]").Text or "")
    except Exception:  # noqa: BLE001
        return ""


def _normalize_tcode(tcode: str) -> str:
    """Accept VA01 and /nVA01. Leave /nex and /nend intact so validation can refuse them."""
    cleaned = (tcode or "").strip()
    upper = cleaned.upper()
    if upper.startswith("/N") and upper not in {"/NEND", "/NEX"}:
        cleaned = cleaned[2:].strip()
    return cleaned.upper()


def _validate_tcode(tcode: str) -> None:
    cleaned = (tcode or "").strip()
    if not cleaned or len(cleaned) > 30:
        raise ToolError("Enter a transaction code such as VA01 or ME21N.")
    if any(char in cleaned for char in "\n\r\t"):
        raise ToolError("The transaction code contains unsupported characters.")
    upper = cleaned.upper()
    if upper in {"/NEND", "/NEX", "/NEND ", "/NEX "}:
        raise ToolError("Bytos Helper will not close every SAP session. Close SAP yourself if you mean to.")


def _validate_field_id(field_id: str) -> None:
    cleaned = (field_id or "").strip()
    if not cleaned.startswith("wnd[") or len(cleaned) > 300:
        raise ToolError("SAP field ids start with wnd[0] or another window id.")
    if any(char in cleaned for char in "\n\r"):
        raise ToolError("The SAP field id contains unsupported characters.")


class SapGuiAdapter:
    """Tool-facing facade. Password fields are rejected for every connector."""

    def __init__(self, connector: SapConnector | None = None) -> None:
        self.connector = connector if connector is not None else default_sap_connector()

    def status_text(self) -> str:
        ok, reason = self.connector.available()
        if not ok:
            return f"SAP GUI Scripting unavailable: {reason}"
        snap = self.connector.snapshot()
        status = classify_status_bar(str(snap.get("status_text") or ""), str(snap.get("status_type") or ""))
        fields = snap.get("fields") or {}
        field_lines = "\n".join(f"  {key} = {value}" for key, value in list(fields.items())[:20])
        lines = [
            "SAP GUI Scripting: available",
            f"System {snap.get('system', '')} client {snap.get('client', '')} user {snap.get('user', '')}",
            f"Transaction: {snap.get('transaction') or 'unknown'}",
            f"Status bar: {status.type_code or '-'} {status.text}".rstrip(),
        ]
        if snap.get("window_title"):
            lines.append(f"Window: {snap['window_title']}")
        if field_lines:
            lines.append("Fields:")
            lines.append(field_lines)
        return "\n".join(lines)

    def start_transaction(self, tcode: str) -> str:
        cleaned = _normalize_tcode(tcode)
        _validate_tcode(cleaned)
        self._require()
        self.connector.start_transaction(cleaned)
        return f"Started transaction {cleaned}."

    def set_field(self, field_id: str, value: str) -> str:
        _validate_field_id(field_id)
        if is_password_field(field_id):
            raise ToolError("Bytos Helper does not type passwords. Enter the password yourself.")
        self._require()
        self.connector.set_field(field_id, value)
        return f"Set {field_id}."

    def press(self, field_id: str) -> str:
        _validate_field_id(field_id)
        self._require()
        self.connector.press(field_id)
        return f"Pressed {field_id}."

    def send_vkey(self, vkey: int) -> str:
        self._require()
        self.connector.send_vkey(int(vkey))
        label = VKEYS.get(int(vkey), f"vkey {vkey}")
        return f"Sent {label}."

    def _require(self) -> None:
        ok, reason = self.connector.available()
        if not ok:
            raise ToolError(reason)
