from __future__ import annotations

from ....domain.jianpu import parse_jianpu_score
from ....domain.musicxml import score_to_jianpu_text
from ....domain.parse.jianpu_text import measure_duration_message
from ....models.common.errors import failure
from ....models.common.messages import LocalizedMessage
from ....models.common.types import AccidentalMode


def validate_jianpu_text(
    text: str,
    *,
    title: str | None = None,
    normalize: bool = True,
    accidental_mode: AccidentalMode = "auto",
    check_measure_durations: bool = False,
) -> tuple[str, list[LocalizedMessage]]:
    try:
        score = parse_jianpu_score(text, title=title)
    except ValueError as exc:
        return text, [failure(exc, "jianpu_syntax")]

    validation_errors: list[LocalizedMessage] = []
    if check_measure_durations:
        for index, measure in enumerate(score.measures, start=1):
            if measure.validation_errors:
                item = measure_duration_message(measure)
                item.params["measureNumber"] = index
                validation_errors.append(item)
    if not normalize:
        return text, validation_errors
    return score_to_jianpu_text(
        score,
        accidental_mode=accidental_mode,
    ), validation_errors
