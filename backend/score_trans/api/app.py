from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from score_trans.config.settings import (
    API_AUTH_DISABLED,
    API_TITLE,
    API_TOKEN,
    API_VERSION,
    CORS_ORIGINS,
    MAX_UPLOAD_REQUEST_BYTES,
)

from ..exec import composition
from ..exec.syntax.actions import SyntaxActions
from ..exec.tasks.actions import TaskActions
from .auth import BearerAuthMiddleware, validate_api_token
from .request_limits import RequestBodyLimitMiddleware
from .responses import register_errors

LOCAL_DEV_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    _init_task_state(app)
    try:
        yield
    finally:
        await app.state.task_actions.runtime.shutdown()


def create_app(
    *,
    api_token: str | None = None,
    auth_disabled: bool | None = None,
    max_upload_request_bytes: int | None = None,
) -> FastAPI:
    effective_token = API_TOKEN if api_token is None else api_token
    effective_auth_disabled = (
        API_AUTH_DISABLED if auth_disabled is None else auth_disabled
    )
    effective_max_upload_request_bytes = (
        MAX_UPLOAD_REQUEST_BYTES
        if max_upload_request_bytes is None
        else max_upload_request_bytes
    )
    validate_api_token(effective_token, disabled=effective_auth_disabled)

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        lifespan=lifespan,
    )
    _init_task_state(app)

    app.state.syntax_actions = SyntaxActions(
        settings=composition.shared_settings_service()
    )
    _install_middleware(
        app,
        effective_token,
        effective_auth_disabled,
        effective_max_upload_request_bytes,
    )
    _register_routes(app)
    register_errors(app)
    return app


def _install_middleware(
    app: FastAPI, token: str, auth_disabled: bool, upload_limit: int
) -> None:
    # CORS — development + Electron production (file:// / null origin).
    _raw_origins = CORS_ORIGINS
    allow_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]
    # Electron packaged app loads from file:// or custom protocol, whose Origin is "null".
    if "null" not in allow_origins:
        allow_origins.append("null")
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_bytes=upload_limit,
    )
    app.add_middleware(
        BearerAuthMiddleware,
        token=token,
        disabled=auth_disabled,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_origin_regex=LOCAL_DEV_ORIGIN_REGEX,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def _register_routes(app: FastAPI) -> None:
    from .ai import routes as ai
    from .convert import routes as convert
    from .correct import routes as correct
    from .export import routes as export_router
    from .files import routes as files
    from .health import routes as health
    from .history import routes as history
    from .jianpu import routes as jianpu
    from .notation import routes as notation
    from .pipeline import routes as pipeline
    from .recognize import routes as recognize
    from .render import routes as render
    from .settings import routes as settings_router
    from .syntax import routes as syntax_router
    from .tasks import routes as tasks

    app.include_router(ai.router)
    app.include_router(health.router)
    app.include_router(convert.router)
    app.include_router(correct.router)
    app.include_router(recognize.router)
    app.include_router(render.router)
    app.include_router(pipeline.router)
    app.include_router(export_router.router)
    app.include_router(files.router)
    app.include_router(history.router)
    app.include_router(jianpu.router)
    app.include_router(notation.router)
    app.include_router(settings_router.router)
    app.include_router(syntax_router.router)
    app.include_router(tasks.router)


def _init_task_state(app: FastAPI) -> None:
    if getattr(app.state, "task_actions", None) is None:
        app.state.task_actions = TaskActions()
    app.state.task_actions.runtime.accepting = True
