import json

import httpx
import pytest

from bytoshelper.connectors.jira import JiraClient, adf_to_text
from bytoshelper.connectors.servicenow import ServiceNowClient
from bytoshelper.connectors.store import CredentialStore, FileSecretBackend, MemorySecretBackend
from bytoshelper.errors import ToolError


def test_file_store_round_trip_is_encrypted(tmp_path):
    store = CredentialStore(FileSecretBackend(tmp_path))
    store.save("jira", {"site": "https://acme.atlassian.net", "email": "a@acme.example", "api_token": "jira-secret"})
    loaded = store.load("jira")
    assert loaded["api_token"] == "jira-secret"
    blob = (tmp_path / "connectors.bin").read_bytes()
    assert b"jira-secret" not in blob
    assert store.configured()["jira"] is True
    assert store.configured()["servicenow"] is False


def test_memory_store_rejects_unknown_slots():
    store = CredentialStore(MemorySecretBackend())
    with pytest.raises(ToolError):
        store.save("paypal", {"token": "x"})


def test_jira_search_and_get_are_read_only():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        assert request.headers["authorization"].startswith("Basic ")
        if request.url.path.endswith("/search/jql"):
            return httpx.Response(
                200,
                json={
                    "issues": [
                        {
                            "key": "SAP-12",
                            "fields": {
                                "summary": "Pricing error on VA01",
                                "status": {"name": "Open"},
                                "assignee": {"displayName": "Ada"},
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "key": "SAP-12",
                "fields": {
                    "summary": "Pricing error on VA01",
                    "status": {"name": "Open"},
                    "issuetype": {"name": "Bug"},
                    "assignee": {"displayName": "Ada"},
                    "description": {
                        "type": "doc",
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Status bar shows E"}]}],
                    },
                    "comment": {"comments": []},
                },
            },
        )

    client = JiraClient(
        site="https://acme.atlassian.net",
        email="a@acme.example",
        api_token="token",
        transport=httpx.MockTransport(handler),
    )
    listing = client.search("project = SAP")
    detail = client.get_issue("sap-12")
    client.close()
    assert "SAP-12" in listing
    assert "Status bar shows E" in detail
    assert ("POST", "/rest/api/3/search/jql") in seen
    assert ("GET", "/rest/api/3/issue/SAP-12") in seen
    assert adf_to_text({"type": "text", "text": "Hello"}) == "Hello"


def test_jira_auth_failure_is_a_tool_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "nope"})

    client = JiraClient(
        site="https://acme.atlassian.net",
        email="a@acme.example",
        api_token="token",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ToolError):
        client.search("project = SAP")
    client.close()


def test_servicenow_search_and_get():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        query = request.url.params.get("sysparm_query", "")
        if query.startswith("number="):
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "number": "INC0010001",
                            "short_description": "VA01 pricing",
                            "state": "2",
                            "priority": "3",
                            "description": "Status bar error",
                            "assigned_to": "Ada",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "result": [
                    {"number": "INC0010001", "short_description": "VA01 pricing", "state": "In Progress", "priority": "3"}
                ]
            },
        )

    client = ServiceNowClient(
        instance="https://acme.service-now.com",
        username="ada",
        password="secret",
        transport=httpx.MockTransport(handler),
    )
    listing = client.search_incidents("priority=3")
    detail = client.get_incident("INC0010001")
    client.close()
    assert "INC0010001" in listing
    assert "In Progress" in detail
    assert "Status bar error" in detail
    raw = json.dumps({"password": "secret"})
    assert "secret" not in listing
    assert raw
