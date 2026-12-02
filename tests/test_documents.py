import pytest

from bytoshelper.documents.excel import excel_overview, excel_read, excel_write
from bytoshelper.documents.pdf import pdf_read, pdf_write
from bytoshelper.documents.word import word_read, word_write
from bytoshelper.errors import ToolError


def test_excel_create_read_and_update(tmp_path):
    path = tmp_path / "orders.xlsx"
    created = excel_write(
        str(path),
        "create",
        sheet="Orders",
        rows=[["Order", "Type"], ["100", "OR"], ["200", "RE"]],
    )
    assert "Created" in created
    overview = excel_overview(str(path))
    assert "Orders" in overview
    preview = excel_read(str(path), sheet="Orders", max_rows=10)
    assert "100" in preview and "OR" in preview
    excel_write(str(path), "set_cell", sheet="Orders", cell="B2", value="TA")
    assert "TA" in excel_read(str(path), sheet="Orders")
    with pytest.raises(ToolError):
        excel_write(str(path), "create", rows=[["x"]])


def test_word_round_trip(tmp_path):
    path = tmp_path / "note.docx"
    word_write(str(path), "create", title="Delivery block", paragraphs=["Order 100 is blocked."])
    text = word_read(str(path))
    assert "Delivery block" in text
    assert "Order 100 is blocked." in text
    word_write(str(path), "append", paragraphs=["Released by the user."])
    assert "Released by the user." in word_read(str(path))


def test_pdf_create_read_and_extract(tmp_path):
    source = tmp_path / "note.pdf"
    pdf_write(str(source), "create_text", text="Sold-to party 1000 is complete.")
    extracted = pdf_read(str(source), include_tables=True)
    assert "Sold-to party 1000" in extracted
    assert "Pages: 1" in extracted
    copy = tmp_path / "page1.pdf"
    pdf_write(str(source), "extract_pages", pages=[1], output_path=str(copy))
    assert "Sold-to party 1000" in pdf_read(str(copy), include_tables=False)


def test_document_tools_refuse_secret_files(tmp_path):
    secret = tmp_path / ".env"
    secret.write_text("XAI_API_KEY=hidden", encoding="utf-8")
    with pytest.raises(ToolError):
        excel_read(str(secret))
