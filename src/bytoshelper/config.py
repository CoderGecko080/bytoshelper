"""Service settings. The desktop client has its own small config file."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from bytoshelper.paths import dotenv_candidates


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=dotenv_candidates() or None,
        extra="ignore",
    )

    xai_api_key: str = ""
    xai_base_url: str = "https://api.x.ai/v1"
    xai_model: str = "grok-4"
    xai_vision_model: str = "grok-2-vision-1212"
    admin_token: str = ""
    bootstrap_user_token: str = ""
    rate_limit_rpm: int = 30
    database_path: str = ""
    host: str = "127.0.0.1"
    port: int = 8787
    max_image_bytes: int = 4_000_000

    @property
    def provider_configured(self) -> bool:
        return bool(self.xai_api_key.strip())


def resolve_model_alias(settings: Settings, alias: str) -> str:
    """Map a public model name to the upstream model id.

    The desktop client only sends the public names. Arbitrary model ids are
    rejected so a stolen access token cannot be used as an open proxy.
    """
    key = alias.strip().lower()
    mapping = {
        "standard": settings.xai_model,
        "vision": settings.xai_vision_model,
        "bytos-standard": settings.xai_model,
        "bytos-vision": settings.xai_vision_model,
    }
    if key not in mapping:
        allowed = ", ".join(sorted(mapping))
        raise ValueError(f"Unknown model '{alias}'. Use one of: {allowed}.")
    return mapping[key]
