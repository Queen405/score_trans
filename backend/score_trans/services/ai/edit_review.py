from __future__ import annotations

import re
from dataclasses import dataclass

from ...domain.parse.jianpu_text import validate_jianpu_text
from ...models.ai.entities import AiChatRun
from ...models.ai.schemas import AiWorkbenchContext
from ...models.syntax.schemas import SyntaxDiagnostic

_EDIT_BLOCK = re.compile(r"```(jianpu|jianpu-selection)\r?\n([\s\S]*?)```")


@dataclass(slots=True)
class AgentEditReview:
    diagnostics: list[SyntaxDiagnostic]
    proposed_text: str
    scope: str
    source_text: str = ""

    @property
    def errors(self) -> list[SyntaxDiagnostic]:
        return [item for item in self.diagnostics if item.severity == "error"]


def review_assistant_edit(content: str, run: AiChatRun) -> AgentEditReview | None:
    """Validate the exact full-page result of a single explicit edit block."""
    if not run.context_json:
        return None
    matches = list(_EDIT_BLOCK.finditer(content))
    if len(matches) != 1:
        return None
    context = AiWorkbenchContext.model_validate_json(run.context_json)
    if not context.jianpu_text:
        return None
    replacement = (matches[0].group(2) or "").removesuffix("\n")
    if matches[0].group(1) == "jianpu-selection":
        selection = context.selection
        if not selection or selection.end <= selection.start:
            return None
        proposed = (
            context.jianpu_text[: selection.start]
            + replacement
            + context.jianpu_text[selection.end :]
        )
    else:
        proposed = replacement
    diagnostics = validate_jianpu_text(proposed, check_measure_durations=True)
    return AgentEditReview(
        diagnostics=diagnostics,
        proposed_text=proposed,
        scope=matches[0].group(1),
    )


def repair_instruction(review: AgentEditReview, scope: str) -> str:
    errors = [
        {
            "line": item.line,
            "column": item.column,
            "measure": item.measure,
            "message": item.message,
        }
        for item in review.errors
    ]
    return (
        "你刚才生成的修改方案未通过 Score Trans 的真实语法校验。"
        f"诊断如下：{errors}。请保留无关内容并修正全部错误。"
        f"只重新输出一个 ```{scope} 代码块，不要输出解释或多个方案。"
    )
