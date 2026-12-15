from ...models.engines import EngineAction, Engines
from ...services.engines.registry import manage, status


def engines(action: EngineAction | None = None) -> Engines:
    return manage(action.engine, action.action) if action else status()
