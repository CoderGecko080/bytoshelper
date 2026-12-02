import pytest

from bytoshelper.errors import ToolError
from bytoshelper.sap.recognize import (
    classify_status_bar,
    classify_surface,
    is_password_field,
    looks_like_logon,
    transaction_from_title,
)
from bytoshelper.sap.scripting import MemorySapConnector, MemorySapSession, SapGuiAdapter


def test_status_bar_types():
    assert classify_status_bar("E: Enter a document date").type_code == "E"
    assert "document date" in classify_status_bar("E: Enter a document date").text
    assert classify_status_bar("Enter sold-to party", "W").type_code == "W"
    assert classify_status_bar("Error: Material 100 is blocked").is_error
    assert classify_status_bar("Standard order 123 has been saved", "S").type_code == "S"


def test_titles_and_fiori():
    assert transaction_from_title("VA01 - Create Sales Order") == "VA01"
    assert transaction_from_title("Create Sales Order - ME21N") == "ME21N"
    assert transaction_from_title("Create Sales Order: Initial Screen") is None
    gui = classify_surface("SAP Easy Access - User menu for SMITH")
    assert gui.kind == "sap_gui"
    fiori = classify_surface("Home", "https://erp.example/sap/bc/ui2/flp#Shell-home")
    assert fiori.kind == "fiori" and fiori.fiori
    assert looks_like_logon("SAP Logon 770")
    assert is_password_field("wnd[0]/usr/pwdRSYST-BCODE")
    assert not is_password_field("wnd[0]/usr/ctxtVBAK-AUART")


def test_scripting_adapter_rejects_passwords_and_records_actions():
    session = MemorySapSession(fields={"wnd[0]/usr/ctxtVBAK-AUART": ""})
    adapter = SapGuiAdapter(MemorySapConnector(session))
    text = adapter.status_text()
    assert "SAP GUI Scripting: available" in text
    assert "VA01" not in text
    assert adapter.start_transaction("va01").startswith("Started")
    assert session.transaction == "VA01"
    adapter.start_transaction("/nME21N")
    assert session.transaction == "ME21N"
    adapter.set_field("wnd[0]/usr/ctxtVBAK-AUART", "OR")
    assert session.fields["wnd[0]/usr/ctxtVBAK-AUART"] == "OR"
    adapter.press("wnd[0]/tbar[0]/btn[0]")
    adapter.send_vkey(4)
    assert session.pressed == ["wnd[0]/tbar[0]/btn[0]"]
    assert session.vkeys == [4]
    with pytest.raises(ToolError):
        adapter.set_field("wnd[0]/usr/pwdRSYST-BCODE", "secret")
    with pytest.raises(ToolError):
        adapter.start_transaction("/nex")
    closed = MemorySapConnector(session)
    closed.set_available(False, "scripting is disabled")
    disabled = SapGuiAdapter(closed)
    assert "unavailable" in disabled.status_text().lower()
    with pytest.raises(ToolError):
        disabled.press("wnd[0]/tbar[0]/btn[11]")
