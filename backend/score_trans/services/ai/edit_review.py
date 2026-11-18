from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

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
    baseline_diagnostics: list[SyntaxDiagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[SyntaxDiagnostic]:
        return [item for item in self.diagnostics if item.severity == "error"]

    @property
    def introduced_errors(self) -> list[SyntaxDiagnostic]:
        """Errors absent from the source, ignoring offsets shifted by an edit."""
        remaining = Counter(_diagnostic_key(item) for item in self.baseline_diagnostics)
        introduced: list[SyntaxDiagnostic] = []
        for item in self.errors:
            key = _diagnostic_key(item)
            if remaining[key] > 0:
                remaining[key] -= 1
            else:
                introduced.append(item)
        return introduced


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
    replacement = (matches[0].group(2) or "").replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n")
    if context.jianpu_text.endswith("\n") and not replacement.endswith("\n"):
        replacement += "\n"
    if matches[0].group(1) == "jianpu" and "\r\n" in context.jianpu_text:
        replacement = replacement.replace("\n", "\r\n")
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
    baseline = validate_jianpu_text(context.jianpu_text, check_measure_durations=True)
    return AgentEditReview(
        diagnostics=diagnostics,
        proposed_text=proposed,
        scope=matches[0].group(1),
        baseline_diagnostics=baseline,
    )


def _diagnostic_key(item: SyntaxDiagnostic) -> tuple[str, str | None, str]:
    return item.severity, item.measure, item.message


def repair_instruction(
    review: AgentEditReview,
    scope: str,
    errors_to_repair: list[SyntaxDiagnostic] | None = None,
) -> str:
    errors = [
        {
            "line": item.line,
            "column": item.column,
            "measure": item.measure,
            "message": item.message,
        }
        for item in (review.errors if errors_to_repair is None else errors_to_repair)
    ]
    return (
        "你刚才生成的修改方案未通过 Score Trans 的真实语法校验。"
        f"诊断如下：{errors}。请保留无关内容并修正全部错误。"
        f"只重新输出一个 ```{scope} 代码块，不要输出解释或多个方案。"
    )
