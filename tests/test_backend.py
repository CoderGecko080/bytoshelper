import json

from fastapi.testclient import TestClient

from bytoshelper.backend.app import create_app
from bytoshelper.config import Settings
from bytoshelper.llm.xai import XaiProvider


def _settings(tmp_path, **overrides) -> Settings:
    values = dict(
        xai_api_key="",
        admin_token="admin-secret",
        bootstrap_user_token="dev-token",
        rate_limit_rpm=30,
        database_path=str(tmp_path / "bytos.db"),
        xai_model="grok-4",
        xai_vision_model="grok-2-vision-1212",
    )
    values.update(overrides)
    return Settings(**values)


def test_health_is_degraded_without_a_provider_key(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path)))
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["llm"] == "degraded"
    assert "grok" not in json.dumps(body).lower()


def test_chat_requires_a_user_token_and_meters_usage(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path)))
    denied = client.post("/v1/chat/completions", json={"model": "standard", "messages": [{"role": "user", "content": "Hello"}]})
    assert denied.status_code == 401

    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer dev-token"},
        json={"model": "standard", "messages": [{"role": "user", "content": "Hello from SAP"}]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["degraded"] is True
    assert body["model"] == "standard"
    assert "demonstration mode" in body["message"]["content"].lower()
    assert "xai" not in body["message"]["content"].lower()
    assert "grok" not in body["message"]["content"].lower()

    usage = client.get("/v1/usage", headers={"Authorization": "Bearer dev-token"})
    assert usage.status_code == 200
    assert usage.json()["requests"] == 1
    assert usage.json()["prompt_tokens"] == body["usage"]["prompt_tokens"]


def test_streaming_emits_deltas_and_records_usage(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path)))
    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer dev-token"},
        json={"model": "vision", "stream": True, "messages": [{"role": "user", "content": "Look at the status bar"}]},
    )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert '"type": "delta"' in response.text
    assert '"type": "done"' in response.text
    assert '"degraded": true' in response.text
    usage = client.get("/v1/usage", headers={"Authorization": "Bearer dev-token"})
    assert usage.json()["requests"] == 1


def test_rejects_unknown_model_alias_and_too_many_images(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path)))
    headers = {"Authorization": "Bearer dev-token"}
    unknown = client.post(
        "/v1/chat/completions",
        headers=headers,
        json={"model": "grok-4", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert unknown.status_code == 400
    images = [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}}
        for _ in range(3)
    ]
    too_many = client.post(
        "/v1/chat/completions",
        headers=headers,
        json={"model": "vision", "messages": [{"role": "user", "content": images}]},
    )
    assert too_many.status_code == 400


def test_rate_limit(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path, rate_limit_rpm=2)))
    headers = {"Authorization": "Bearer dev-token"}
    payload = {"model": "standard", "messages": [{"role": "user", "content": "Hi"}]}
    assert client.post("/v1/chat/completions", headers=headers, json=payload).status_code == 200
    assert client.post("/v1/chat/completions", headers=headers, json=payload).status_code == 200
    blocked = client.post("/v1/chat/completions", headers=headers, json=payload)
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"]


def test_admin_can_mint_a_token(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path)))
    missing = client.post("/v1/admin/users", json={"name": "ada", "rpm": 5})
    assert missing.status_code == 401
    created = client.post(
        "/v1/admin/users",
        headers={"Authorization": "Bearer admin-secret"},
        json={"name": "ada", "rpm": 5},
    )
    assert created.status_code == 200
    token = created.json()["token"]
    assert token.startswith("bytos_")
    chat = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {token}"},
        json={"model": "standard", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert chat.status_code == 200


def test_admin_endpoint_is_closed_when_unset(tmp_path):
    client = TestClient(create_app(settings=_settings(tmp_path, admin_token="")))
    response = client.post(
        "/v1/admin/users",
        headers={"Authorization": "Bearer anything"},
        json={"name": "ada"},
    )
    assert response.status_code == 503


def test_upstream_auth_failure_does_not_echo_the_key(tmp_path):
    secret = "super-secret-provider-key"
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {secret}"
        return httpx.Response(401, json={"error": secret})

    provider = XaiProvider(
        api_key=secret,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    client = TestClient(create_app(settings=_settings(tmp_path, xai_api_key=secret), provider=provider))
    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer dev-token"},
        json={"model": "standard", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert response.status_code == 502
    assert secret not in response.text
    assert client.get("/health").json()["llm"] == "ready"
