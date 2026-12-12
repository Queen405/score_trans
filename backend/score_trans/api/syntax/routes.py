from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ..dependencies import get_syntax_actions
from ...exec.syntax.actions import SyntaxActions
from ...models.common.errors import ValidationSuperseded
from ...models.syntax.schemas import SyntaxValidateRequest, SyntaxValidateResponse

router = APIRouter(prefix="/syntax", tags=["syntax"])


async def _wait_disconnect(request: Request) -> None:
    while True:
        if (await request.receive())["type"] == "http.disconnect":
            return


@router.post("/validate", response_model=SyntaxValidateResponse)
async def validate_syntax(
    req: SyntaxValidateRequest,
    request: Request,
    actions: SyntaxActions = Depends(get_syntax_actions),
) -> SyntaxValidateResponse:
    try:
        return await actions.validate(req, lambda: _wait_disconnect(request))
    except ValidationSuperseded as exc:
        raise HTTPException(status_code=409, detail="Validation superseded") from exc
