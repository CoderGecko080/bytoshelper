"""Bytos Helper API.

The desktop client sends chat turns here. This process holds the upstream
credential, enforces per-user rate limits, and records token usage for billing.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from bytoshelper import __version__
from bytoshelper.config import Settings, resolve_model_alias
from bytoshelper.errors import AuthenticationError, ProviderError
from bytoshelper.llm.factory import build_provider
from bytoshelper.llm.provider import LLMProvider
from bytoshelper.llm.types import ChatResult, StreamEvent
from bytoshelper.paths import default_database_path
from bytoshelper.rate_limit import SlidingWindowLimiter
from bytoshelper.storage import Database, User

MAX_MESSAGES = 40
MAX_TEXT_CHARS = 100_000
MAX_IMAGES = 2


class ChatRequest(BaseModel):
    model: str = "standard"
    messages: list[dict[str, Any]] = Field(default_factory=list)
    tools: list[dict[str, Any]] | None = None
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = Field(default=None, le=8192)


class CreateUserRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    rpm: int = Field(default=30, ge=1, le=600)


def _bearer(authorization: str | None) -> str:
    if not authorization:
        return ""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    return token.strip()


def _image_byte_count(messages: list[dict[str, Any]]) -> tuple[int, int]:
    count = 0
    total = 0
    for message in messages:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") != "image_url":
                continue
            count += 1
            url = ""
            image = part.get("image_url")
            if isinstance(image, dict):
                url = str(image.get("url") or "")
            elif isinstance(image, str):
                url = image
            if "," in url:
                total += len(url.split(",", 1)[1]) * 3 // 4
            else:
                total += len(url)
    return count, total


def validate_chat_request(request: ChatRequest, max_image_bytes: int) -> None:
    if not request.messages:
        raise HTTPException(status_code=400, detail="At least one message is required.")
    if len(request.messages) > MAX_MESSAGES:
        raise HTTPException(status_code=400, detail="Too many messages in one request.")
    for message in request.messages:
        content = message.get("content", "")
        if isinstance(content, str) and len(content) > MAX_TEXT_CHARS:
            raise HTTPException(status_code=400, detail="A message is too large.")
    images, image_bytes = _image_byte_count(request.messages)
    if images > MAX_IMAGES:
        raise HTTPException(status_code=400, detail="Send at most two images in one request.")
    if image_bytes > max_image_bytes:
        raise HTTPException(status_code=400, detail="An image is too large. Downscale it first.")


def create_app(
    settings: Settings | None = None,
    provider: LLMProvider | None = None,
    database: Database | None = None,
    limiter: SlidingWindowLimiter | None = None,
) -> FastAPI:
    settings = settings or Settings()
    provider = provider or build_provider(settings)
    if database is None:
        path = Path(settings.database_path) if settings.database_path else default_database_path()
        database = Database(path)
    database.ensure_bootstrap_user(settings.bootstrap_user_token, settings.rate_limit_rpm)
    limiter = limiter or SlidingWindowLimiter(settings.rate_limit_rpm)

    app = FastAPI(title="Bytos Helper Service", version=__version__)
    app.state.settings = settings
    app.state.provider = provider
    app.state.database = database
    app.state.limiter = limiter

    def current_user(authorization: str | None = Header(default=None)) -> User:
        try:
            return database.authenticate(_bearer(authorization))
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    @app.get("/health")
    def health() -> dict[str, str]:
        mode = "degraded" if provider.degraded else "ready"
        return {"status": "ok", "llm": mode, "version": __version__}

    @app.get("/v1/usage")
    def usage(user: User = Depends(current_user)) -> dict[str, Any]:
        summary = database.usage_summary(user.id)
        return {
            "requests": summary.requests,
            "prompt_tokens": summary.prompt_tokens,
            "completion_tokens": summary.completion_tokens,
            "by_model": summary.by_model,
        }

    @app.post("/v1/admin/users")
    def create_user(
        body: CreateUserRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        admin = settings.admin_token.strip()
        if not admin:
            raise HTTPException(status_code=503, detail="The admin token is not configured.")
        presented = _bearer(authorization)
        if not presented or presented != admin:
            raise HTTPException(status_code=401, detail="Admin token rejected.")
        import secrets

        token = "bytos_" + secrets.token_urlsafe(24)
        user = database.create_user(body.name, token, body.rpm)
        return {"user_id": user.id, "name": user.name, "token": token, "rpm": user.rpm}

    @app.post("/v1/chat/completions")
    async def chat(body: ChatRequest, user: User = Depends(current_user)) -> Any:
        validate_chat_request(body, settings.max_image_bytes)
        decision = limiter.check(user.id, user.rpm)
        headers = {
            "X-RateLimit-Limit": str(decision.limit),
            "X-RateLimit-Remaining": str(decision.remaining),
        }
        if not decision.allowed:
            raise HTTPException(
                status_code=429,
                detail={"message": "Rate limit exceeded", "retry_after": round(decision.retry_after, 2)},
                headers={**headers, "Retry-After": str(max(1, int(decision.retry_after) + 1))},
            )
        try:
            upstream_model = resolve_model_alias(settings, body.model)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        request_id = "req_" + uuid.uuid4().hex
        if body.stream:
            return StreamingResponse(
                _stream(
                    provider=provider,
                    database=database,
                    user=user,
                    request_id=request_id,
                    public_model=body.model,
                    upstream_model=upstream_model,
                    body=body,
                ),
                media_type="text/event-stream",
                headers=headers,
            )
        try:
            result = await provider.acomplete(
                model=upstream_model,
                messages=body.messages,
                tools=body.tools,
                temperature=body.temperature,
                max_tokens=body.max_tokens,
            )
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        _record(database, user, request_id, upstream_model, result)
        return {
            "id": request_id,
            "model": body.model,
            "message": result.message(),
            "usage": result.usage(),
            "degraded": result.degraded,
        }

    return app


def _record(
    database: Database,
    user: User,
    request_id: str,
    model: str,
    result: ChatResult,
) -> None:
    database.record_usage(
        user_id=user.id,
        request_id=request_id,
        model=model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated=result.estimated,
    )


async def _stream(
    *,
    provider: LLMProvider,
    database: Database,
    user: User,
    request_id: str,
    public_model: str,
    upstream_model: str,
    body: ChatRequest,
) -> AsyncIterator[str]:
    usage: dict[str, int | bool] | None = None
    degraded = provider.degraded
    try:
        async for event in provider.astream(
            model=upstream_model,
            messages=body.messages,
            tools=body.tools,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
        ):
            if event.type == "usage" and event.usage:
                usage = event.usage
            yield _sse(event.to_dict())
    except ProviderError as exc:
        yield _sse(StreamEvent(type="error", message=str(exc)).to_dict())
    if usage:
        database.record_usage(
            user_id=user.id,
            request_id=request_id,
            model=upstream_model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            estimated=bool(usage.get("estimated")),
        )
    yield _sse(
        {
            "type": "done",
            "id": request_id,
            "model": public_model,
            "degraded": degraded,
            "usage": usage,
        }
    )


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"
