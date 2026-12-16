from __future__ import annotations
from ...models.score import (
    JianpuPitch,
    JianpuScore,
)
from .notation_types import (
    JianpuOptions,
    ParsedToken,
)


def score_tokens(score: JianpuScore) -> tuple[JianpuOptions, list[ParsedToken]]:
    options = JianpuOptions(
        key=score.target_key,
        beats=score.beats,
        beat_type=score.beat_type,
        title=score.title,
        tempo=score.tempo,
        instrument_profile=score.instrument_profile,
    )
    tokens: list[ParsedToken] = []
    for measure in score.measures:
        for event in measure.events:
            if event.kind == "rest":
                tokens.append(ParsedToken("rest", "0", event.duration))
                continue
            pitch = event.pitches[0] if event.pitches else JianpuPitch(1)
            tokens.append(
                ParsedToken(
                    "note",
                    str(pitch.degree),
                    event.duration,
                    pitch.octave,
                    pitch.accidental,
                )
            )
        tokens.append(ParsedToken("bar", "|"))
    return options, tokens
