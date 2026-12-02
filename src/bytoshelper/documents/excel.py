"""Excel tools. openpyxl writes workbooks. pandas builds the text preview."""

from __future__ import annotations

from typing import Any

from openpyxl import Workbook, load_workbook

from bytoshelper.documents.common import refuse_overwrite, resolve_document
from bytoshelper.errors import ToolError


def excel_overview(path: str) -> str:
    resolved = resolve_document(path, must_exist=True)
    workbook = load_workbook(resolved, read_only=True, data_only=True)
    try:
        lines = [f"Workbook: {resolved.name}"]
        for name in workbook.sheetnames:
            sheet = workbook[name]
            lines.append(f"- {name}: about {sheet.max_row or 0} rows by {sheet.max_column or 0} columns")
        return "\n".join(lines)
    finally:
        workbook.close()


def excel_read(path: str, sheet: str | None = None, max_rows: int = 50) -> str:
    import pandas as pd

    resolved = resolve_document(path, must_exist=True)
    limit = max(1, min(int(max_rows), 100))
    workbook = load_workbook(resolved, read_only=True, data_only=True)
    try:
        names = workbook.sheetnames
    finally:
        workbook.close()
    target = sheet or (names[0] if names else None)
    if target is None or target not in names:
        raise ToolError(f"Sheet not found. Available sheets: {', '.join(names)}")
    frame = pd.read_excel(resolved, sheet_name=target, nrows=limit + 1, engine="openpyxl")
    truncated = len(frame) > limit
    preview = frame.head(limit)
    csv_text = preview.to_csv(index=False)
    note = f"Showing {min(limit, len(frame))} rows from '{target}'."
    if truncated:
        note += " More rows exist."
    return note + "\n" + csv_text


def excel_write(path: str, operation: str, sheet: str = "Sheet", rows: list[list[Any]] | None = None, cell: str | None = None, value: Any = None) -> str:
    operation = (operation or "").strip().lower()
    if rows is not None and not isinstance(rows, list):
        raise ToolError("rows must be a list of rows.")
    if operation == "create":
        resolved = resolve_document(path, must_exist=False)
        refuse_overwrite(resolved)
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = sheet or "Sheet"
        for row in rows or []:
            worksheet.append([_cell(item) for item in row])
        workbook.save(resolved)
        workbook.close()
        return f"Created {resolved.name} with {len(rows or [])} row(s)."
    resolved = resolve_document(path, must_exist=True)
    workbook = load_workbook(resolved)
    try:
        if sheet not in workbook.sheetnames:
            raise ToolError(f"Sheet not found. Available sheets: {', '.join(workbook.sheetnames)}")
        worksheet = workbook[sheet]
        if operation == "set_cell":
            if not cell:
                raise ToolError("set_cell requires a cell such as B2.")
            worksheet[cell] = _cell(value)
            workbook.save(resolved)
            return f"Updated {cell} on {sheet}."
        if operation == "append_rows":
            count = 0
            for row in rows or []:
                worksheet.append([_cell(item) for item in row])
                count += 1
            workbook.save(resolved)
            return f"Appended {count} row(s) to {sheet}."
        raise ToolError("operation must be create, set_cell, or append_rows.")
    finally:
        workbook.close()


def _cell(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
