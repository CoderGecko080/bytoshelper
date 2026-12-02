"""Heuristics for SAP GUI titles, status-bar messages, and Fiori surfaces.

These functions are pure so they can be tested without a Windows desktop.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Transaction codes look like VA01, ME21N, FB60, ZMM01, /UI2/FLP is handled separately.
_TCODE = re.compile(r"\b([A-Z][A-Z0-9]{1,5}\d[A-Z0-9]{0,4})\b")
_STATUS = re.compile(
    r"^\s*(?:(?P<type>[SEWAI])\s*[:|\-]\s*)?(?P<text>.+?)\s*$",
    re.IGNORECASE,
)
_TYPE_WORDS = {
    "error": "E",
    "warning": "W",
    "success": "S",
    "information": "I",
    "info": "I",
    "abort": "A",
}

_GUI_HINTS = ("sap easy access", "sap logon", "sap gui")
_FIORI_HINTS = ("fiori", "launchpad")
_FIORI_URL_HINTS = ("fiori", "sap/bc/ui2", "sap/bc/ui5", "#shell-home", "ui2/flp")


@dataclass(frozen=True)
class StatusMessage:
    type_code: str
    text: str

    @property
    def is_error(self) -> bool:
        return self.type_code in {"E", "A"}


@dataclass(frozen=True)
class Surface:
    kind: str
    title: str
    transaction: str | None
    fiori: bool


def classify_status_bar(raw: str, message_type: str | None = None) -> StatusMessage:
    """Parse a status-bar dump.

    Scripting exposes message type separately (`S`, `W`, `E`, `A`, `I`).
    A text dump may instead start with `E:` or the word `Error:`.
    """
    text = (raw or "").strip()
    explicit = (message_type or "").strip().upper()[:1]
    if explicit in {"S", "W", "E", "A", "I"}:
        return StatusMessage(explicit, text)
    if not text:
        return StatusMessage("", "")
    match = _STATUS.match(text)
    if not match:
        return StatusMessage("", text)
    prefix = (match.group("type") or "").upper()
    body = (match.group("text") or "").strip()
    if prefix in {"S", "W", "E", "A", "I"} and body.lower() != text.lower():
        return StatusMessage(prefix, body)
    lowered = text.lower()
    for word, code in _TYPE_WORDS.items():
        if lowered.startswith(word + ":") or lowered.startswith(word + " "):
            remainder = text.split(":", 1)[-1].strip() if ":" in text else text[len(word):].strip(" :-")
            return StatusMessage(code, remainder or text)
    return StatusMessage("", text)


def transaction_from_title(title: str) -> str | None:
    """Return a transaction code when the window title actually carries one.

    SAP dynpro titles are often sentences (`Create Sales Order: Initial Screen`)
    and do not include the code. Those return None so the caller uses scripting.
    """
    cleaned = (title or "").strip()
    if not cleaned:
        return None
    # "VA01 - Create Sales Order" or "Create Sales Order - VA01"
    head = cleaned.split("-", 1)[0].strip()
    tail = cleaned.split("-")[-1].strip()
    for candidate in (head, tail):
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}\d[A-Z0-9]{0,4}", candidate):
            return candidate
    return None


def looks_like_sap_gui(title: str) -> bool:
    lowered = (title or "").lower()
    if any(hint in lowered for hint in _GUI_HINTS):
        return True
    if transaction_from_title(title):
        return True
    return "sap" in lowered and "fiori" not in lowered


def looks_like_fiori(title: str, url: str | None = None) -> bool:
    lowered = (title or "").lower()
    if any(hint in lowered for hint in _FIORI_HINTS):
        return True
    location = (url or "").lower()
    return any(hint in location for hint in _FIORI_URL_HINTS)


def looks_like_logon(title: str) -> bool:
    lowered = (title or "").lower()
    return "sap logon" in lowered or "saplogon" in lowered


def classify_surface(title: str, url: str | None = None) -> Surface:
    fiori = looks_like_fiori(title, url)
    if fiori:
        kind = "fiori"
    elif looks_like_sap_gui(title):
        kind = "sap_gui"
    else:
        kind = "other"
    return Surface(
        kind=kind,
        title=title or "",
        transaction=None if fiori else transaction_from_title(title or ""),
        fiori=fiori,
    )


def is_password_field(field_id: str) -> bool:
    """SAP GUI password controls use a pwd id segment, for example pwdRSYST-BCODE."""
    upper = (field_id or "").upper()
    if "PASSWORD" in upper or "PASSWORT" in upper:
        return True
    segments = re.split(r"[\\/]", upper)
    return any(segment.startswith("PWD") or segment.startswith("PWDR") for segment in segments)
