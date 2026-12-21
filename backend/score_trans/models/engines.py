from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

Engine = Literal["audiveris", "copista-cpu", "copista-cuda"]


class EngineAction(BaseModel):
    engine: Engine
    action: Literal["default", "install", "remove", "cancel", "check", "directory"]
    directory: str | None = None


class Component(BaseModel):
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    size: int = Field(gt=0)
    expanded: int = Field(gt=0)


class Release(BaseModel):
    version: str = Field(min_length=1, max_length=80)
    components: dict[str, Component]


class Catalog(BaseModel):
    protocol: Literal[1]
    platforms: dict[str, dict[Engine, Release]]


class Engines(BaseModel):
    default: Engine = "audiveris"
    directories: dict[Engine, str] = {}
    default_directory: str = ""
    installed: dict[Engine, str] = {}
    available: dict[Engine, Release] = {}
    busy: Engine | None = None
    progress: int = 0
    error: str = ""
    gpu: bool = False
