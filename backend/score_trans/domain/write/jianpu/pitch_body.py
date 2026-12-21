from __future__ import annotations
from ....models.common.types import AccidentalMode
from ....models.score import Event
from ...notation.accidentals import pitch_to_token


def _grace_mark_tokens(event: Event, accidental_mode: AccidentalMode) -> list[str]:
    tokens = []
    for position, pitches in (("q", event.grace_before), ("h", event.grace_after)):
        if pitches:
            grace_tokens = ",".join(
                pitch_to_token(pitch, accidental_mode=accidental_mode)
                for pitch in pitches
            )
            tokens.append(f"^{position}{{{grace_tokens}}}")
    return tokens


def _pitch_body(event: Event, accidental_mode: AccidentalMode) -> str:
    if event.kind == "rest":
        body = "0"
    else:
        tokens = [
            pitch_to_token(pitch, accidental_mode=accidental_mode)
            for pitch in event.pitches
        ]
        body = (
            "[" + "+".join(tokens) + "]"
            if len(tokens) > 1
            else tokens[0]
            if tokens
            else "0"
        )
    return body


def _fraction_token(event: Event, body: str) -> str:
    tie_in = "~" if event.tie_stop else ""
    tie_out = "~" if event.tie_start else ""
    slur_in = "(" if event.slur_start else ""
    slur_out = ")" if event.slur_stop else ""
    length = f"{event.duration.numerator}/{event.duration.denominator}"
    return f"{slur_in}{length}${tie_in}{body}{tie_out}${slur_out}"
