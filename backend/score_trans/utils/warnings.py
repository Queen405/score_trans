from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from ..models.common.messages import LocalizedMessage, msg, technical

_LOGGER = logging.getLogger("score_trans")
_Identity = tuple[str, frozenset[tuple[str, str | int | float]], str | None]
_ACTIVE: ContextVar[tuple[list[LocalizedMessage], set[_Identity]] | None] = ContextVar(
    "score_trans_warning_collector", default=None
)
_install_lock = threading.Lock()
_handler_installed = False


def _identity(message: LocalizedMessage) -> _Identity:
    return message.key, frozenset(message.params.items()), message.detail


class _WarningCollectorHandler(logging.Handler):
    """捕获 ``score_trans`` logger 树下的 WARNING+ 记录到当前上下文收集器。

    仅当上下文内存在活跃收集器时才记录，避免对全局日志造成额外开销。
    """

    def emit(self, record: logging.LogRecord) -> None:
        collector = _ACTIVE.get()
        if collector is None:
            return
        message = getattr(record, "localized", None)
        if not isinstance(message, LocalizedMessage):
            try:
                text = record.getMessage()
            except (TypeError, ValueError, KeyError):
                text = str(record.msg)
            if not text:
                return
            message = technical("warning.other", text)
        collected, seen = collector
        identity = _identity(message)
        if identity not in seen:
            seen.add(identity)
            collected.append(message)


def _ensure_handler_installed() -> None:
    global _handler_installed
    if _handler_installed:
        return
    with _install_lock:
        if _handler_installed:
            return
        _LOGGER.addHandler(_WarningCollectorHandler(level=logging.WARNING))
        _handler_installed = True


@contextmanager
def collect_warnings() -> Iterator[list[LocalizedMessage]]:
    """捕获上下文作用域内 ``score_trans`` 的 WARNING+ 日志消息。

    幂等安装一次 handler；``asyncio.to_thread`` 会复制当前 contextvars，
    故在后台任务线程内同样可捕获。嵌套时内层收集器独立于外层。
    """
    _ensure_handler_installed()
    collected: list[LocalizedMessage] = []
    token = _ACTIVE.set((collected, set()))
    try:
        yield collected
    finally:
        _ACTIVE.reset(token)


def dedupe_preserve_order(items: list[LocalizedMessage]) -> list[LocalizedMessage]:
    seen: set[_Identity] = set()
    result: list[LocalizedMessage] = []
    for item in items:
        identity = _identity(item)
        if identity not in seen:
            seen.add(identity)
            result.append(item)
    return result


def localized_warning(
    logger: logging.Logger, key: str, template: str, **params: object
) -> None:
    """Log the technical text and carry its structured user message together."""
    data = {
        k: v if isinstance(v, (str, int, float)) else str(v) for k, v in params.items()
    }
    logger.warning(template, *data.values(), extra={"localized": msg(key, **data)})
