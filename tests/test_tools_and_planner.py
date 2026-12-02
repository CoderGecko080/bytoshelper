from fastapi.testclient import TestClient

from bytoshelper.backend.app import create_app
from bytoshelper.client.planner import HttpPlanner, aggregate_sse
from bytoshelper.config import Settings
from bytoshelper.connectors.store import CredentialStore, MemorySecretBackend
from bytoshelper.desktop.input import RecordingInputBackend
from bytoshelper.errors import ProviderError, ToolError
from bytoshelper.sap.scripting import MemorySapConnector, SapGuiAdapter
from bytoshelper.tools import ToolContext, build_registry


def test_registry_covers_the_v01_tool_set_and_blocks_passwords():
    context = ToolContext(
        credentials=CredentialStore(MemorySecretBackend()),
        sap=SapGuiAdapter(MemorySapConnector()),
        inputs=RecordingInputBackend(),
    )
    registry = build_registry(context)
    names = set(registry.names())
    for required in [
        "capture_screen",
        "read_ui_tree",
        "ocr_screen",
        "sap_status",
        "sap_set_field",
        "excel_read",
        "word_write",
        "pdf_read",
        "jira_search",
        "servicenow_get",
        "mouse_click",
    ]:
        assert required in names
    mutating = {spec.name for spec in registry._tools.values() if spec.mutates}
    assert "sap_set_field" in mutating
    assert "sap_status" not in mutating
    assert "jira_search" not in mutating
    try:
        registry.get("sap_set_field").handler({"field_id": "wnd[0]/usr/pwdRSYST-BCODE", "value": "secret"})
    except ToolError as exc:
        assert "password" in str(exc).lower()
    else:
        raise AssertionError("password field should be refused")
    outcome = registry.get("type_text").handler({"text": "OR"})
    assert outcome.ok
    assert context.inputs.actions[-1].payload["text"] == "OR"


def test_http_planner_talks_to_the_service(tmp_path):
    settings = Settings(
        xai_api_key="",
        bootstrap_user_token="dev-token",
        database_path=str(tmp_path / "bytos.db"),
        admin_token="admin",
    )
    app = create_app(settings=settings)
    http = TestClient(app)
    planner = HttpPlanner("http://testserver", "dev-token", client=http)
    message = planner.complete([{"role": "user", "content": "Hello"}], [])
    assert message["degraded"] is True
    assert "demonstration mode" in message["content"].lower()
    health = planner.health()
    assert health["llm"] == "degraded"


def test_sse_aggregation_builds_tool_calls():
    lines = [
        'data: {"type":"delta","text":"Looking"}',
        'data: {"type":"tool_call_delta","index":0,"id":"call_1","name":"sap_status","arguments":"{}"}',
        'data: {"type":"done","degraded":false,"usage":{"prompt_tokens":1,"completion_tokens":1}}',
    ]
    folded = aggregate_sse(lines)
    assert folded["content"] == "Looking"
    assert folded["tool_calls"][0]["function"]["name"] == "sap_status"
    try:
        aggregate_sse(['data: {"type":"error","message":"The service rate limit was reached."}'])
    except ProviderError as exc:
        assert "rate limit" in str(exc).lower()
    else:
        raise AssertionError("stream errors should raise")
