import io

from PIL import Image

from bytoshelper.desktop.hotkey import GlobalStopHotkey
from bytoshelper.desktop.images import downscale_image
from bytoshelper.desktop.input import RecordingInputBackend, guard_hotkey, guard_text
from bytoshelper.desktop.ocr import recognize_image
from bytoshelper.desktop.screenshot import capture_primary_screen
from bytoshelper.desktop.uia import read_ui_tree
from bytoshelper.errors import ToolError
from bytoshelper.observe import DesktopObserver
from bytoshelper.sap.scripting import MemorySapConnector, MemorySapSession, SapGuiAdapter, UnavailableSapConnector


def test_downscale_shrinks_a_large_png():
    buffer = io.BytesIO()
    Image.new("RGB", (2400, 1600), "navy").save(buffer, format="PNG")
    original = buffer.getvalue()
    jpeg = downscale_image(original, max_width=1024, max_height=768, quality=50)
    assert len(jpeg) < len(original)
    with Image.open(io.BytesIO(jpeg)) as image:
        assert image.format == "JPEG"
        assert image.width <= 1024
        assert image.height <= 768


def test_capture_ocr_and_ui_tree_degrade_without_crashing():
    shot = capture_primary_screen()
    assert shot.available or "unavailable" in shot.summary().lower()
    image = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(image, format="PNG")
    recognised = recognize_image(image.getvalue())
    assert recognised.summary()
    tree = read_ui_tree(title_contains="SAP")
    assert tree.summary()


def test_hotkey_is_inactive_off_windows():
    started = GlobalStopHotkey(lambda: None).start()
    if __import__("sys").platform == "win32":
        assert started in {True, False}
    else:
        assert started is False


def test_input_guards_and_recording_backend():
    backend = RecordingInputBackend()
    backend.click(10, 20)
    backend.type_text("OR")
    backend.hotkey(guard_hotkey(["ctrl", "s"]))
    assert [action.kind for action in backend.actions] == ["click", "type", "hotkey"]
    try:
        guard_text("")
        raise AssertionError("empty text should be refused")
    except ToolError:
        pass
    try:
        guard_hotkey(["ctrl", "alt", "delete", "shift", "a"])
        raise AssertionError("too many keys should be refused")
    except ToolError:
        pass


def test_observer_reports_scripting_and_logon():
    session = MemorySapSession(transaction="VA01", status_text="Enter sold-to party", status_type="E")
    observer = DesktopObserver(
        SapGuiAdapter(MemorySapConnector(session)),
        title_provider=lambda: "SAP Logon 770",
    )
    text = observer.observe()
    assert "SAP Logon" in text
    assert "password" in text.lower()
    assert "VA01" in text
    assert "Enter sold-to party" in text

    quiet = DesktopObserver(
        SapGuiAdapter(UnavailableSapConnector("SAP GUI is not open")),
        title_provider=lambda: None,
    )
    degraded = quiet.observe()
    assert "unavailable" in degraded.lower()
