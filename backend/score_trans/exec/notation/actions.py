from __future__ import annotations

from ...models.common.types import (
    SUPPORTED_INSTRUMENT_PROFILES,
)
from ...models.notation.schemas import (
    InstrumentProfileCatalog,
)
from ...services.jianpu.catalog import profile_catalog


class NotationActions:
    def list_instrument_profiles(self) -> list[InstrumentProfileCatalog]:
        return [profile_catalog(profile) for profile in SUPPORTED_INSTRUMENT_PROFILES]
