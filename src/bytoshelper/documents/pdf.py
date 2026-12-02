"""PDF reading, page extraction, and a simple Latin-text writer.

pypdf and pdfplumber read existing files. Creating a designed PDF is limited
in v0.1 to plain text pages so the tool has no extra rendering dependency.
"""

from __future__ import annotations

from pypdf import PdfReader, PdfWriter

from bytoshelper.documents.common import refuse_overwrite, resolve_document
from bytoshelper.errors import ToolError


def pdf_read(path: str, max_pages: int = 10, include_tables: bool = True) -> str:
    resolved = resolve_document(path, must_exist=True)
    reader = PdfReader(str(resolved))
    limit = max(1, min(int(max_pages), 20))
    meta = reader.metadata
    title = ""
    if meta is not None:
        title = str(meta.title or "")
    lines = [
        f"PDF: {resolved.name}",
        f"Pages: {len(reader.pages)}",
    ]
    if title:
        lines.append(f"Title: {title}")
    for index, page in enumerate(reader.pages[:limit], start=1):
        text = page.extract_text() or ""
        lines.append(f"--- page {index} ---")
        lines.append(text.strip()[:4000] or "(no extractable text)")
    if len(reader.pages) > limit:
        lines.append(f"… {len(reader.pages) - limit} more pages")
    if include_tables:
        lines.append(extract_tables_text(resolved, max_pages=limit))
    return "\n".join(lines)


def extract_tables_text(path, max_pages: int = 5) -> str:
    import pdfplumber

    lines = ["Tables:"]
    found = 0
    with pdfplumber.open(str(path)) as pdf:
        for index, page in enumerate(pdf.pages[:max_pages], start=1):
            tables = page.extract_tables() or []
            for table in tables[:3]:
                found += 1
                lines.append(f"Table on page {index}:")
                for row in (table or [])[:30]:
                    cells = ["" if cell is None else str(cell).replace("\n", " ") for cell in row]
                    lines.append(" | ".join(cells))
    if found == 0:
        lines.append("(none detected)")
    return "\n".join(lines)


def format_table(table: list[list[object | None]]) -> str:
    lines = []
    for row in table:
        cells = ["" if cell is None else str(cell) for cell in row]
        lines.append(" | ".join(cells))
    return "\n".join(lines)


def pdf_write(path: str, operation: str, text: str = "", pages: list[int] | None = None, output_path: str = "") -> str:
    operation = (operation or "").strip().lower()
    if operation == "create_text":
        resolved = resolve_document(path, must_exist=False)
        refuse_overwrite(resolved)
        if not text.strip():
            raise ToolError("create_text needs the text to put on the page.")
        payload = simple_text_pdf(text)
        resolved.write_bytes(payload)
        return f"Created {resolved.name}."
    if operation == "extract_pages":
        source = resolve_document(path, must_exist=True)
        if not output_path:
            raise ToolError("extract_pages needs output_path.")
        target = resolve_document(output_path, must_exist=False)
        refuse_overwrite(target)
        if not pages:
            raise ToolError("extract_pages needs a list of 1-based page numbers.")
        reader = PdfReader(str(source))
        writer = PdfWriter()
        for number in pages:
            index = int(number) - 1
            if index < 0 or index >= len(reader.pages):
                raise ToolError(f"Page {number} is outside 1..{len(reader.pages)}.")
            writer.add_page(reader.pages[index])
        with target.open("wb") as handle:
            writer.write(handle)
        return f"Wrote {len(pages)} page(s) to {target.name}."
    raise ToolError("operation must be create_text or extract_pages.")


def simple_text_pdf(text: str) -> bytes:
    """Build a one-page PDF with Helvetica text. Characters outside Latin-1 are replaced."""
    lines = _wrap(text.replace("\r\n", "\n").replace("\r", "\n"), width=90)[:40]
    commands = ["BT", "/F1 11 Tf", "50 800 Td", "14 TL"]
    for index, line in enumerate(lines):
        safe = line.encode("latin-1", errors="replace").decode("latin-1")
        safe = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if index == 0:
            commands.append(f"({safe}) Tj")
        else:
            commands.append("T*")
            commands.append(f"({safe}) Tj")
    commands.append("ET")
    stream = ("\n".join(commands) + "\n").encode("latin-1", errors="replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    header = b"%PDF-1.4\n"
    chunks = [header]
    offsets = [0]
    cursor = len(header)
    for number, body in enumerate(objects, start=1):
        offsets.append(cursor)
        piece = f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        chunks.append(piece)
        cursor += len(piece)
    xref_at = cursor
    xref = [f"xref\n0 {len(objects) + 1}\n", "0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref.append(f"{offset:010d} 00000 n \n")
    trailer = (
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    )
    return b"".join(chunks) + "".join(xref).encode("ascii") + trailer.encode("ascii")


def _wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        words = paragraph.split(" ")
        current = ""
        for word in words:
            trial = word if not current else current + " " + word
            if len(trial) <= width:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word[:width]
        if current:
            lines.append(current)
    return lines or [""]
