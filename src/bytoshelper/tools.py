"""Build the tool set the language model is allowed to call."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

from bytoshelper.agent.tools import ToolOutcome, ToolRegistry, ToolSpec, object_schema
from bytoshelper.connectors.jira import JiraClient
from bytoshelper.connectors.servicenow import ServiceNowClient
from bytoshelper.connectors.store import CredentialStore
from bytoshelper.desktop.input import (
    InputBackend,
    default_input_backend,
    guard_click,
    guard_hotkey,
    guard_text,
)
from bytoshelper.desktop.ocr import recognize_image
from bytoshelper.desktop.screenshot import capture_primary_screen
from bytoshelper.desktop.uia import read_ui_tree
from bytoshelper.documents.excel import excel_overview, excel_read, excel_write
from bytoshelper.documents.pdf import pdf_read, pdf_write
from bytoshelper.documents.word import word_read, word_write
from bytoshelper.errors import ToolError
from bytoshelper.sap.recognize import is_password_field
from bytoshelper.sap.scripting import SapGuiAdapter, default_sap_connector


@dataclass
class ToolContext:
    credentials: CredentialStore
    sap: SapGuiAdapter
    inputs: InputBackend
    vision: bool = False


def build_registry(context: ToolContext) -> ToolRegistry:
    registry = ToolRegistry()

    def add(name: str, description: str, parameters: dict[str, Any], mutates: bool, handler) -> None:
        registry.add(ToolSpec(name, description, parameters, mutates, handler))

    add(
        "capture_screen",
        "Capture the primary screen and downscale it. Prefer the UI tree and SAP scripting first. "
        "The vision model receives the image on the following turn; the standard model receives the summary only.",
        object_schema({}),
        False,
        lambda args: _capture(context),
    )
    add(
        "read_ui_tree",
        "Read the Windows UI Automation tree. Prefer this over mouse clicks. "
        "Optional title_contains limits the tree to one window, such as a browser showing Fiori.",
        object_schema(
            {
                "title_contains": {"type": "string"},
                "max_depth": {"type": "integer"},
            }
        ),
        False,
        lambda args: _ui(args),
    )
    add(
        "ocr_screen",
        "Run OCR on a fresh downscaled screenshot. Use this when labels are visible but not exposed as controls.",
        object_schema({}),
        False,
        lambda args: _ocr(),
    )
    add(
        "sap_status",
        "Read the SAP GUI session: system, client, transaction, status bar, and known fields. "
        "Call this after every SAP change.",
        object_schema({}),
        False,
        lambda args: ToolOutcome(context.sap.status_text()),
    )
    add(
        "sap_start_transaction",
        "Start an SAP transaction such as VA01 or ME21N. Do not pass /nend or /nex.",
        object_schema({"tcode": {"type": "string"}}, ["tcode"]),
        True,
        lambda args: ToolOutcome(context.sap.start_transaction(str(args.get("tcode", "")))),
    )
    add(
        "sap_set_field",
        "Set an SAP GUI field by its scripting id, for example wnd[0]/usr/ctxtVBAK-AUART. "
        "Password fields are refused.",
        object_schema(
            {"field_id": {"type": "string"}, "value": {"type": "string"}},
            ["field_id", "value"],
        ),
        True,
        lambda args: _sap_set(context, args),
    )
    add(
        "sap_press",
        "Press an SAP GUI control by id, for example wnd[0]/tbar[0]/btn[11] to save. "
        "Saving and posting still require the user to approve this call.",
        object_schema({"field_id": {"type": "string"}}, ["field_id"]),
        True,
        lambda args: ToolOutcome(context.sap.press(str(args.get("field_id", "")))),
    )
    add(
        "sap_send_vkey",
        "Send an SAP virtual key to the main window. 0 Enter, 3 F3 back, 4 F4 value help, "
        "8 F8 execute, 12 F12 cancel.",
        object_schema({"vkey": {"type": "integer"}}, ["vkey"]),
        True,
        lambda args: ToolOutcome(context.sap.send_vkey(int(args.get("vkey", -1)))),
    )
    add(
        "mouse_click",
        "Click a screen coordinate. Use this only when SAP GUI Scripting and UI Automation cannot reach the control.",
        object_schema(
            {
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "button": {"type": "string"},
                "clicks": {"type": "integer"},
            },
            ["x", "y"],
        ),
        True,
        lambda args: _click(context, args),
    )
    add(
        "type_text",
        "Type text into the focused control. Do not use this for passwords.",
        object_schema({"text": {"type": "string"}}, ["text"]),
        True,
        lambda args: _type(context, args),
    )
    add(
        "press_hotkey",
        "Press a short keyboard shortcut, for example keys ['ctrl','s']. Prefer SAP scripting when it is available.",
        object_schema({"keys": {"type": "array", "items": {"type": "string"}}}, ["keys"]),
        True,
        lambda args: _hotkey(context, args),
    )
    add(
        "excel_overview",
        "List sheets in an Excel workbook.",
        object_schema({"path": {"type": "string"}}, ["path"]),
        False,
        lambda args: ToolOutcome(excel_overview(str(args.get("path", "")))),
    )
    add(
        "excel_read",
        "Read rows from an Excel sheet as CSV text. Defaults to the first sheet and 50 rows.",
        object_schema(
            {
                "path": {"type": "string"},
                "sheet": {"type": "string"},
                "max_rows": {"type": "integer"},
            },
            ["path"],
        ),
        False,
        lambda args: ToolOutcome(
            excel_read(
                str(args.get("path", "")),
                args.get("sheet"),
                int(args.get("max_rows") or 50),
            )
        ),
    )
    add(
        "excel_write",
        "Create a workbook or update cells. operation is create, set_cell, or append_rows. "
        "create refuses to overwrite an existing file.",
        object_schema(
            {
                "path": {"type": "string"},
                "operation": {"type": "string"},
                "sheet": {"type": "string"},
                "cell": {"type": "string"},
                "value": {},
                "rows": {"type": "array"},
            },
            ["path", "operation"],
        ),
        True,
        lambda args: ToolOutcome(
            excel_write(
                str(args.get("path", "")),
                str(args.get("operation", "")),
                str(args.get("sheet") or "Sheet"),
                args.get("rows"),
                args.get("cell"),
                args.get("value"),
            )
        ),
    )
    add(
        "word_read",
        "Read paragraphs and tables from a Word document.",
        object_schema({"path": {"type": "string"}}, ["path"]),
        False,
        lambda args: ToolOutcome(word_read(str(args.get("path", "")))),
    )
    add(
        "word_write",
        "Create a Word document or append paragraphs. operation is create or append. "
        "create refuses to overwrite an existing file.",
        object_schema(
            {
                "path": {"type": "string"},
                "operation": {"type": "string"},
                "title": {"type": "string"},
                "paragraphs": {"type": "array", "items": {"type": "string"}},
            },
            ["path", "operation"],
        ),
        True,
        lambda args: ToolOutcome(
            word_write(
                str(args.get("path", "")),
                str(args.get("operation", "")),
                str(args.get("title") or ""),
                args.get("paragraphs"),
            )
        ),
    )
    add(
        "pdf_read",
        "Extract text and tables from a PDF.",
        object_schema({"path": {"type": "string"}, "max_pages": {"type": "integer"}}, ["path"]),
        False,
        lambda args: ToolOutcome(pdf_read(str(args.get("path", "")), int(args.get("max_pages") or 10))),
    )
    add(
        "pdf_write",
        "Create a plain-text PDF (operation create_text) or copy pages to a new file "
        "(operation extract_pages with pages and output_path). Existing files are not overwritten.",
        object_schema(
            {
                "path": {"type": "string"},
                "operation": {"type": "string"},
                "text": {"type": "string"},
                "pages": {"type": "array", "items": {"type": "integer"}},
                "output_path": {"type": "string"},
            },
            ["path", "operation"],
        ),
        True,
        lambda args: ToolOutcome(
            pdf_write(
                str(args.get("path", "")),
                str(args.get("operation", "")),
                str(args.get("text") or ""),
                args.get("pages"),
                str(args.get("output_path") or ""),
            )
        ),
    )
    add(
        "connector_status",
        "Report whether Jira, ServiceNow, and the service access token are stored. Never returns secrets.",
        object_schema({}),
        False,
        lambda args: _connector_status(context),
    )
    add(
        "jira_search",
        "Search Jira Cloud with JQL. Read-only. Credentials come from Settings.",
        object_schema({"jql": {"type": "string"}, "max_results": {"type": "integer"}}, ["jql"]),
        False,
        lambda args: _jira_search(context, args),
    )
    add(
        "jira_get",
        "Read one Jira issue by key, for example SAP-12. Read-only.",
        object_schema({"key": {"type": "string"}}, ["key"]),
        False,
        lambda args: _jira_get(context, args),
    )
    add(
        "servicenow_search",
        "Search ServiceNow incidents with an encoded query, for example priority=1^state=1. Read-only.",
        object_schema({"query": {"type": "string"}, "max_results": {"type": "integer"}}),
        False,
        lambda args: _snow_search(context, args),
    )
    add(
        "servicenow_get",
        "Read one ServiceNow incident by number (INC0010001) or sys_id. Read-only.",
        object_schema({"number": {"type": "string"}}, ["number"]),
        False,
        lambda args: _snow_get(context, args),
    )
    return registry


def default_context(credentials: CredentialStore | None = None, vision: bool = False) -> ToolContext:
    return ToolContext(
        credentials=credentials or CredentialStore(),
        sap=SapGuiAdapter(default_sap_connector()),
        inputs=default_input_backend(),
        vision=vision,
    )


def _capture(context: ToolContext) -> ToolOutcome:
    shot = capture_primary_screen()
    images = [shot.jpeg] if shot.available and shot.jpeg else None
    text = shot.summary()
    if context.vision and images:
        text += " The vision model will receive this downscaled image."
    return ToolOutcome(text, ok=shot.available, images=images)


def _ui(args: dict[str, Any]) -> ToolOutcome:
    result = read_ui_tree(
        title_contains=args.get("title_contains"),
        max_depth=int(args.get("max_depth") or 3),
    )
    return ToolOutcome(result.summary(), ok=result.available or bool(result.text))


def _ocr() -> ToolOutcome:
    shot = capture_primary_screen()
    if not shot.available:
        return ToolOutcome(shot.summary(), ok=False)
    recognised = recognize_image(shot.jpeg)
    return ToolOutcome(recognised.summary(), ok=recognised.available)


def _sap_set(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    field_id = str(args.get("field_id", ""))
    if is_password_field(field_id):
        raise ToolError("Bytos Helper does not type passwords. Enter the password yourself.")
    return ToolOutcome(context.sap.set_field(field_id, str(args.get("value", ""))))


def _require_input(context: ToolContext) -> None:
    if not context.inputs.available:
        raise ToolError(context.inputs.reason)


def _click(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    _require_input(context)
    x = int(args.get("x"))
    y = int(args.get("y"))
    button = str(args.get("button") or "left")
    clicks = int(args.get("clicks") or 1)
    guard_click(x, y, button, clicks)
    context.inputs.click(x, y, button, clicks)
    return ToolOutcome(f"Clicked {button} at ({x}, {y}).")


def _type(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    _require_input(context)
    text = str(args.get("text") or "")
    lowered = text.lower()
    if "password" in lowered and len(text) < 40:
        raise ToolError("Bytos Helper does not type passwords. Enter the password yourself.")
    guard_text(text)
    context.inputs.type_text(text)
    return ToolOutcome(f"Typed {len(text)} characters.")


def _hotkey(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    _require_input(context)
    keys = guard_hotkey(list(args.get("keys") or []))
    context.inputs.hotkey(keys)
    return ToolOutcome("Pressed " + "+".join(keys) + ".")


def _connector_status(context: ToolContext) -> ToolOutcome:
    flags = context.credentials.configured()
    lines = [
        f"Jira: {'stored' if flags.get('jira') else 'not stored'}",
        f"ServiceNow: {'stored' if flags.get('servicenow') else 'not stored'}",
        f"Service access token: {'stored' if flags.get('backend-token') else 'not stored'}",
    ]
    return ToolOutcome("\n".join(lines))


def _jira_credentials(context: ToolContext) -> JiraClient:
    payload = context.credentials.load("jira") or {}
    return JiraClient(
        site=str(payload.get("site") or ""),
        email=str(payload.get("email") or ""),
        api_token=str(payload.get("api_token") or ""),
    )


def _jira_search(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    client = _jira_credentials(context)
    try:
        return ToolOutcome(client.search(str(args.get("jql") or ""), int(args.get("max_results") or 20)))
    finally:
        client.close()


def _jira_get(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    client = _jira_credentials(context)
    try:
        return ToolOutcome(client.get_issue(str(args.get("key") or "")))
    finally:
        client.close()


def _snow_credentials(context: ToolContext) -> ServiceNowClient:
    payload = context.credentials.load("servicenow") or {}
    return ServiceNowClient(
        instance=str(payload.get("instance") or ""),
        username=str(payload.get("username") or ""),
        password=str(payload.get("password") or ""),
    )


def _snow_search(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    client = _snow_credentials(context)
    try:
        return ToolOutcome(
            client.search_incidents(str(args.get("query") or ""), int(args.get("max_results") or 20))
        )
    finally:
        client.close()


def _snow_get(context: ToolContext, args: dict[str, Any]) -> ToolOutcome:
    client = _snow_credentials(context)
    try:
        return ToolOutcome(client.get_incident(str(args.get("number") or "")))
    finally:
        client.close()


def decode_data_url(url: str) -> bytes:
    """Used by tests that want to inspect an attached screenshot."""
    _, _, encoded = url.partition(",")
    return base64.b64decode(encoded)
