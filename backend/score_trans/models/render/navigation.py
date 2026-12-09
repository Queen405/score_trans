from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


class PageNavigationRequest(BaseModel):
    svg_file_ids: list[
        Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
    ] = Field(min_length=1, max_length=32)
    build_missing: bool = False


class PagePlaybackRange(BaseModel):
    start: int
    end: int
    ppq: int


class PageNavigationLayout(BaseModel):
    drawing: str
    margin_y: float
    footer_y: float
    features: list[str]


class PageNavigation(BaseModel):
    svg_file_id: str
    status: Literal["ready", "uncached", "missing", "invalid"]
    source_ids: list[str] = Field(default_factory=list)
    playback: PagePlaybackRange | None = None
    layout: PageNavigationLayout | None = None
