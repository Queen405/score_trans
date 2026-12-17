from __future__ import annotations

from ...services.settings.api_keys import provider_api_key
from ...services.settings.defaults import configured_settings_dao
from ...services.settings.provider_profiles import (
    provider_endpoint,
    resolve_provider_profile,
    resolve_provider_profile_or_default,
)
from .core.protocols import VisionJianpuProvider
from .core.registry import create_provider


def create_review_provider(
    provider: VisionJianpuProvider | str | None = None,
) -> VisionJianpuProvider:
    """Create the configured vision client used by measure proofreading."""
    if provider is not None and not isinstance(provider, str):
        return provider
    settings = configured_settings_dao().get_all()
    profile = resolve_provider_profile_or_default("ai", settings.get("ai_provider"))
    if provider:
        profile = resolve_provider_profile("ai", provider)
    base_url, model = provider_endpoint(settings, "ai", profile)
    return create_provider(
        profile.provider,
        base_url=base_url,
        model=model,
        api_key=provider_api_key(settings, "ai", profile.id),
    )
