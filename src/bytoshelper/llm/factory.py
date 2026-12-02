"""Select the live provider or the local demonstration provider."""

from __future__ import annotations

from bytoshelper.config import Settings
from bytoshelper.llm.mock import MockProvider
from bytoshelper.llm.xai import XaiProvider


def build_provider(settings: Settings) -> MockProvider | XaiProvider:
    key = settings.xai_api_key.strip()
    if not key:
        return MockProvider()
    return XaiProvider(api_key=key, base_url=settings.xai_base_url)
