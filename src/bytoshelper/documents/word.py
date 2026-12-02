"""Word tools backed by python-docx."""

from __future__ import annotations

from docx import Document

from bytoshelper.documents.common import refuse_overwrite, resolve_document
from bytoshelper.errors import ToolError


def word_read(path: str, max_paragraphs: int = 200) -> str:
    resolved = resolve_document(path, must_exist=True)
    document = Document(str(resolved))
    limit = max(1, min(int(max_paragraphs), 400))
    paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
    shown = paragraphs[:limit]
    lines = [f"Document: {resolved.name}", f"Paragraphs: {len(paragraphs)}"]
    lines.extend(shown)
    if len(paragraphs) > limit:
        lines.append(f"… {len(paragraphs) - limit} more paragraphs")
    for index, table in enumerate(document.tables[:5], start=1):
        lines.append(f"Table {index}:")
        for row in table.rows[:20]:
            cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def word_write(path: str, operation: str, title: str = "", paragraphs: list[str] | None = None) -> str:
    operation = (operation or "").strip().lower()
    if paragraphs is not None and not isinstance(paragraphs, list):
        raise ToolError("paragraphs must be a list of strings.")
    if operation == "create":
        resolved = resolve_document(path, must_exist=False)
        refuse_overwrite(resolved)
        document = Document()
        if title:
            document.add_heading(title, level=1)
        for paragraph in paragraphs or []:
            document.add_paragraph(str(paragraph))
        document.save(resolved)
        return f"Created {resolved.name}."
    if operation == "append":
        resolved = resolve_document(path, must_exist=False)
        if resolved.exists():
            document = Document(str(resolved))
        else:
            document = Document()
        for paragraph in paragraphs or []:
            document.add_paragraph(str(paragraph))
        document.save(resolved)
        return f"Appended {len(paragraphs or [])} paragraph(s) to {resolved.name}."
    raise ToolError("operation must be create or append.")
