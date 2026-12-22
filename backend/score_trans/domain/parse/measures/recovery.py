"""按原文位置记录不可解析小节，播放时仅静音对应声线。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ....models.common.messages import msg
from ....models.common.types import (
    InstrumentProfile,
)
from ....models.score import (
    Beat,
    Event,
    JianpuScore,
    Measure,
)
from ....models.syntax.schemas import (
    SyntaxDiagnostic,
)
from ...notation.jianpu_tokens import (
    DURATION_PREFIXES,
    TUPLET_TOKEN,
)
from ..notation_types import JianpuSyntaxError, _Token, _utf16_length
from ..syntax.parse_events import _measure_level_mark, _parse_event_token
from ..syntax.parse_tuplets import _tuplet_standalone_mark


def _remap_part_syntax_error(
    error: JianpuSyntaxError,
    text: str,
    part_start: int,
) -> JianpuSyntaxError:
    """Re-anchor a part-body syntax error to document coordinates.

    ``_strip_page_marker_lines`` blanks markers in place, so code-point and
    UTF-16 offsets inside the part body align one-to-one with ``text`` from
    ``part_start`` onward.
    """
    token = error.token
    base_utf16 = _utf16_length(text[:part_start])
    return JianpuSyntaxError(
        _Token(
            value=token.value,
            line=text.count("\n", 0, part_start) + token.line,
            column=token.column,
            start_utf16=(
                base_utf16 + token.start_utf16
                if token.start_utf16 is not None
                else None
            ),
            end_utf16=(
                base_utf16 + token.end_utf16 if token.end_utf16 is not None else None
            ),
            measure=token.measure,
        ),
        error.localized,
    )


def _attach_recovered_syntax_errors(
    score: JianpuScore,
    recovery: _PreviewRecovery,
    text: str,
    part_start: int,
) -> None:
    """Attach measure-local recovery errors to their placeholder measures.

    ``_parse_score_tokens`` records one error per source measure index and
    flushes an empty placeholder at that index, so the measure count and
    numbering stay intact. End-of-input errors (a pending slide/trill with no
    target note) may point one past the last measure; clamp those onto the
    final measure instead of adding a phantom bar.
    """
    messages: dict[int, list[str]] = {}
    if not score.measures:
        return
    for index, error in sorted(recovery.errors.items()):
        target = min(max(index, 0), len(score.measures) - 1)
        messages.setdefault(target, []).append(
            _remap_part_syntax_error(error, text, part_start).detail
        )
    for index, details in messages.items():
        measure = score.measures[index]
        existing = [measure.syntax_error] if measure.syntax_error else []
        measure.syntax_error = "；".join([*existing, *details])
    if recovery.playback:
        for index, lanes in recovery.muted_lanes.items():
            if index >= len(score.measures):
                raise recovery.errors[index]
            measure = score.measures[index]
            for lane in lanes:
                _silence_lane(measure, lane)
            measure.validation_errors.clear()
            _normalize_parsed_measure(measure)


@dataclass(slots=True)
class _PreviewRecovery:
    """Per-request recovery; strict parsing never creates this state."""

    playback: bool = False
    muted_lanes: dict[int, set[int]] = field(default_factory=dict)
    errors: dict[int, JianpuSyntaxError] = field(default_factory=dict)
    lexical_errors: dict[int, JianpuSyntaxError] = field(default_factory=dict)
    context_warnings: dict[str, SyntaxDiagnostic] = field(default_factory=dict)
    warnings: dict[int, list[SyntaxDiagnostic]] = field(default_factory=dict)
    profiles: dict[int, InstrumentProfile] = field(default_factory=dict)
    initial_measure_number: int = 1

    def setting_valid(self, name: str) -> None:
        self.context_warnings.pop(name, None)

    def failed(
        self, index: int, error: JianpuSyntaxError, *, local: bool = False
    ) -> None:
        if (
            self.playback
            and not local
            and (
                _playback_structure_token(error.token.value)
                or error.localized.key.startswith(
                    (
                        "diagnostic.laneOverflow",
                        "diagnostic.ending",
                        "diagnostic.multiRestEnd",
                        "diagnostic.multiRestRepeat",
                    )
                )
            )
        ):
            raise error
        self.errors.setdefault(index, error)
        setting = _context_setting(error)
        if setting:
            diagnostic = error.diagnostic()
            self.context_warnings[setting] = diagnostic.model_copy(
                update={
                    "id": "live-context-" + diagnostic.id,
                    "severity": "warning",
                    "description": msg("diagnostic.context." + setting),
                }
            )


def _playback_structure_token(raw: str) -> bool:
    """Tokens whose corruption could change the subsequent playback timeline."""
    return bool(
        raw.startswith(
            (
                "{",
                "}",
                "*",
                ":",
                "tempo",
                "instrument",
                "1=",
                "key=",
                "time=",
                "/L:",
                "/C:",
            )
        )
        or re.match(r"^1\s*=", raw)
        or re.fullmatch(r"[^\s$]*/[^\s$]*", raw)
        or raw in {"&", "="}
    )


def _playback_token_duration(token: _Token) -> Fraction | None:
    """Recover an explicitly known duration without trying to repair the pitch."""
    raw = token.value
    group = TUPLET_TOKEN.fullmatch(raw)
    if group is not None:
        return _tuplet_duration(group)
    if _measure_level_mark(raw) is not None or _tuplet_standalone_mark(raw) is not None:
        return Fraction(0)
    try:
        event = _parse_event_token(token)
    except JianpuSyntaxError:
        # A wrong scale degree 8/9 still has an unambiguous rhythmic affix.
        # Only accept if the rest of the token parses as a normal event.
        if "$" in raw or not re.search(r"[89]", raw):
            return None
        try:
            event = _parse_event_token(replace(token, value=re.sub(r"[89]", "1", raw)))
        except JianpuSyntaxError:
            return None
    # w0 defines the entire bar, not an additive rhythmic duration. If it
    # occurs alongside an error we cannot infer the intended longer span.
    return None if event.measure_rest else event.duration


def _normalize_parsed_measure(measure: Measure) -> None:
    target = Fraction(measure.beats_per_measure * 4, measure.beat_type)
    beat_duration = Fraction(4, measure.beat_type)
    measure.duration = target
    measure.beats = [
        Beat(index=i + 1, duration=beat_duration, start=i * beat_duration)
        for i in range(measure.beats_per_measure)
    ]
    cursor = Fraction(0, 1)
    for event in measure.events:
        if event.start is None:
            event.start = cursor
        beat_index = min(
            measure.beats_per_measure - 1, max(0, int(event.start / beat_duration))
        )
        measure.beats[beat_index].events.append(event)
        cursor = event.start + event.duration
    actual = measure.span_duration
    if actual < target:
        measure.validation_errors.append(f"小节少拍：实际 {actual}，目标 {target}")
    elif actual > target:
        measure.validation_errors.append(f"小节超拍：实际 {actual}，目标 {target}")


def _silence_lane(measure: Measure, lane: int) -> None:
    voice = str(lane)
    events = [e for e in measure.events if (e.voice or "1") == voice]
    if len(events) == 1 and events[0].generated and events[0].kind == "rest":
        return
    duration = max(measure.duration, measure.span_duration)
    measure.events = [e for e in measure.events if (e.voice or "1") != voice]
    measure.events.append(
        Event(
            kind="rest",
            duration=duration,
            start=Fraction(0),
            voice=events[0].voice if events else voice,
            generated=True,
            hidden=True,
        )
    )


def _context_setting(error: JianpuSyntaxError) -> str | None:
    raw = error.token.value.strip()
    setting = None
    if raw.startswith("1=") or re.match(r"^1\s*=", raw):
        setting = "key"
    elif re.fullmatch(r"\d+/\d+", raw):
        setting = "meter"
    elif raw.startswith("tempo"):
        setting = "tempo"
    elif raw.startswith("instrument"):
        setting = "instrument"
    return setting


def _tuplet_duration(group: re.Match[str]) -> Fraction | None:
    length = group["length"]
    try:
        duration = DURATION_PREFIXES.get(length) or Fraction(length or "1")
    except (ValueError, ZeroDivisionError):
        return None
    return duration if duration > 0 else None
