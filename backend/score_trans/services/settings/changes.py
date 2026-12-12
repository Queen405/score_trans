"""将一次设置表单展开为配置变更。先确定模型归属，再写端点和密钥。"""

from __future__ import annotations

from ...models.settings.provider_profiles import LlmProviderKind
from ...models.settings.schemas import SettingsUpdateRequest
from ...models.settings.snapshot import SettingsSnapshot
from .api_keys import provider_api_key_name
from .provider_profiles import (
    resolve_provider_profile,
    resolve_provider_profile_or_default,
)

_ROLES: tuple[LlmProviderKind, ...] = ("ocr", "ai", "assistant")


def apply_settings(values: SettingsSnapshot, request: SettingsUpdateRequest) -> None:
    """空字符串表示清空。未传和 null 保留当前值。"""
    fields = request.model_dump(exclude_none=True)
    for role in _ROLES:
        provider = fields.pop(f"{role}_provider", None)
        key = fields.pop(f"{role}_api_key", None)
        if provider is None and key is None:
            continue
        selected = f"{role}_provider"
        profile = (
            resolve_provider_profile(role, provider)
            if provider is not None
            else resolve_provider_profile_or_default(role, values.get(selected))
        )
        if provider is not None or values.get(selected) != profile.id:
            values[selected] = profile.id
            values[f"{role}_base_url"] = profile.base_url
            values[f"{role}_model"] = profile.model
            if role == "ocr":
                values["ocr_fallback_model"] = profile.fallback_model
        key_name = provider_api_key_name(profile.id)
        if key is not None:
            values[key_name] = key
        values[f"{role}_api_key"] = values.get(key_name, "")

    if request.measure_number_mode is not None:
        fields["show_measure_numbers"] = request.measure_number_mode != "none"
    elif request.show_measure_numbers is not None:
        fields["measure_number_mode"] = (
            "all" if request.show_measure_numbers else "none"
        )
    for name, value in fields.items():
        values[name] = str(int(value)) if isinstance(value, bool) else str(value)
