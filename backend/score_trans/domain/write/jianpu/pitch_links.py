from __future__ import annotations
from ....models.score import Event
from ...notation.mark_catalog import PERFORMANCE_MARKS
from ...notation.performance_marks import event_mark_ids, mark_token


_CONTINUOUS_SLIDE_TOKEN = mark_token("continuous-slide") or "lh"


def _prefix_marks(event: Event, tokens: list[str]) -> None:
    articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    for mark in event_mark_ids(
        articulations,
        list(event.ornaments),
        list(event.technical),
    ):
        if mark == "trill-mark" and event.trill_start:
            continue
        token = mark_token(mark)
        if token:
            tokens.append(f"^{token}")


def _tuplet_prefixes(event: Event) -> list[str]:
    prefixes: list[str] = []
    if event.dynamic:
        prefixes.append(f"\\{event.dynamic}")
    all_marks = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    for mark in event_mark_ids(
        all_marks,
        list(event.ornaments),
        list(event.technical),
    ):
        token = mark_token(mark)
        if token:
            prefixes.append(f"^{token}")
    if event.slide_stop:
        prefixes.append(f"^{_CONTINUOUS_SLIDE_TOKEN}")
    return prefixes


def _join_prefixes(prefixes: list[str], body: str) -> str:
    separator = ""
    if prefixes and prefixes[-1].startswith("^"):
        last = prefixes[-1][1:]
        combined = last + body
        if any(
            len(mark.token) > len(last) and combined.startswith(mark.token)
            for mark in PERFORMANCE_MARKS
        ):
            separator = " "
    body = separator.join([*prefixes, body])
    return body
