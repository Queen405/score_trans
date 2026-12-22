"""和弦名标记（MusicXML harmony / 简谱 /C:）的纯领域规则与格式转换。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from ...models.score import TextBlock

KIND_SUFFIX: dict[str, str] = {
    "major": "",
    "minor": "m",
    "augmented": "aug",
    "diminished": "dim",
    "dominant": "7",
    "major-seventh": "maj7",
    "minor-seventh": "m7",
    "diminished-seventh": "dim7",
    "half-diminished": "m7b5",
    "minor-major-seventh": "mMaj7",
    "major-sixth": "6",
    "minor-sixth": "m6",
    "suspended-second": "sus2",
    "suspended-fourth": "sus4",
    "dominant-ninth": "9",
    "major-ninth": "maj9",
    "minor-ninth": "m9",
    "dominant-11th": "11",
    "major-11th": "maj11",
    "minor-11th": "m11",
    "dominant-13th": "13",
    "major-13th": "maj13",
    "minor-13th": "m13",
}

REVERSE_KIND_SUFFIX: dict[str, str] = {}
for _kind, _suffix in KIND_SUFFIX.items():
    REVERSE_KIND_SUFFIX.setdefault(_suffix, _kind)

_ALTER_SYMBOLS: dict[int, str] = {0: "", 1: "#", -1: "b", 2: "##", -2: "bb"}
_PITCH_NAME = re.compile(r"^([A-G])((?:##|bb|#|b)?)$")


@dataclass(slots=True)
class ChordSpec:
    root_step: str = "C"
    root_alter: int = 0
    kind: str = "major"
    kind_text: str = ""
    kind_text_explicit: bool = False
    bass_step: str = ""
    bass_alter: int = 0


def pitch_name(step: str, alter: int) -> str:
    symbol = _ALTER_SYMBOLS.get(alter)
    if symbol is None:
        symbol = "#" * alter if alter > 0 else "b" * (-alter)
    return f"{step}{symbol}"


def parse_pitch(text: str) -> tuple[str, int] | None:
    match = _PITCH_NAME.fullmatch(text.strip())
    if not match:
        return None
    step, symbol = match.group(1), match.group(2)
    alter = 0
    if symbol in ("#", "##"):
        alter = len(symbol)
    elif symbol in ("b", "bb"):
        alter = -len(symbol)
    return step, alter


def _alter_value(text: str | None) -> int:
    if not text or not text.strip():
        return 0
    try:
        return int(Fraction(text.strip()))
    except (ValueError, ZeroDivisionError):
        return 0


def kind_suffix(spec: ChordSpec) -> str:
    if spec.kind_text_explicit:
        return spec.kind_text
    return KIND_SUFFIX.get(spec.kind, spec.kind)


def chord_display(spec: ChordSpec) -> str:
    root = pitch_name(spec.root_step, spec.root_alter)
    bass = f"/{pitch_name(spec.bass_step, spec.bass_alter)}" if spec.bass_step else ""
    return f"{root}{kind_suffix(spec)}{bass}"


def chord_attributes(spec: ChordSpec) -> dict[str, str]:
    return {
        "root_step": spec.root_step,
        "root_alter": str(spec.root_alter),
        "kind": spec.kind,
        "kind_text": spec.kind_text,
        "kind_text_explicit": "1" if spec.kind_text_explicit else "0",
        "bass_step": spec.bass_step,
        "bass_alter": str(spec.bass_alter) if spec.bass_step else "",
    }


def chord_spec_from_attributes(attributes: dict[str, str]) -> ChordSpec:
    bass_step = attributes.get("bass_step", "")
    return ChordSpec(
        root_step=attributes.get("root_step", "C") or "C",
        root_alter=_alter_value(attributes.get("root_alter")),
        kind=attributes.get("kind", "major") or "major",
        kind_text=attributes.get("kind_text", ""),
        kind_text_explicit=attributes.get("kind_text_explicit", "0") == "1",
        bass_step=bass_step,
        bass_alter=_alter_value(attributes.get("bass_alter")) if bass_step else 0,
    )


def chord_spec_from_label(label: str) -> ChordSpec:
    text = "".join(label.split())
    if not text:
        raise ValueError("Empty chord label")
    bass_step, bass_alter = "", 0
    if "/" in text:
        head, _, tail = text.rpartition("/")
        bass = parse_pitch(tail)
        if bass is not None and head:
            bass_step, bass_alter = bass
            text = head
    root_match = re.match(r"^([A-G])((?:##|bb|#|b)?)(.*)$", text)
    if not root_match:
        raise ValueError(f"Invalid chord root in {label!r}")
    root_step, symbol, suffix = root_match.groups()
    root_alter = 0
    if symbol in ("#", "##"):
        root_alter = len(symbol)
    elif symbol in ("b", "bb"):
        root_alter = -len(symbol)

    if not suffix:
        kind, kind_text, explicit = "major", "", False
    elif suffix in REVERSE_KIND_SUFFIX:
        kind = REVERSE_KIND_SUFFIX[suffix]
        kind_text, explicit = suffix, False
    else:
        kind, kind_text, explicit = "other", suffix, True
    return ChordSpec(
        root_step=root_step,
        root_alter=root_alter,
        kind=kind,
        kind_text=kind_text,
        kind_text_explicit=explicit,
        bass_step=bass_step,
        bass_alter=bass_alter,
    )


def chord_to_textblock(
    spec: ChordSpec,
    start: Fraction,
    *,
    lane: int = 1,
    measure_number: str | int | None = None,
    staff: str | None = None,
) -> TextBlock:
    return TextBlock(
        text=chord_display(spec),
        role="chord",
        measure_number=measure_number,
        start=Fraction(start),
        placement="above",
        staff=staff,
        direction_kind="harmony",
        direction_attributes=chord_attributes(spec),
        direction_lane=max(1, lane),
    )


def textblock_to_chord(block: TextBlock) -> ChordSpec:
    if block.direction_attributes.get("root_step"):
        return chord_spec_from_attributes(block.direction_attributes)
    return chord_spec_from_label(block.text)


def _transpose_pitch(
    step: str, alter: int, semitones: int, prefer_flats: bool
) -> tuple[str, int]:
    base_pitch = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[step]
    target = (base_pitch + alter + semitones) % 12
    sharp_names = [
        ("C", 0),
        ("C", 1),
        ("D", 0),
        ("D", 1),
        ("E", 0),
        ("F", 0),
        ("F", 1),
        ("G", 0),
        ("G", 1),
        ("A", 0),
        ("A", 1),
        ("B", 0),
    ]
    flat_names = [
        ("C", 0),
        ("D", -1),
        ("D", 0),
        ("E", -1),
        ("E", 0),
        ("F", 0),
        ("G", -1),
        ("G", 0),
        ("A", -1),
        ("A", 0),
        ("B", -1),
        ("B", 0),
    ]
    return (flat_names if prefer_flats else sharp_names)[target]


def transpose_chord_spec(
    spec: ChordSpec, semitones: int, target_key: str = "C"
) -> ChordSpec:
    flat_keys = {"F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb"}
    prefer_flats = target_key in flat_keys or target_key.endswith("b")
    root_step, root_alter = _transpose_pitch(
        spec.root_step, spec.root_alter, semitones, prefer_flats
    )
    bass_step, bass_alter = spec.bass_step, spec.bass_alter
    if spec.bass_step:
        bass_step, bass_alter = _transpose_pitch(
            spec.bass_step, spec.bass_alter, semitones, prefer_flats
        )
    return ChordSpec(
        root_step=root_step,
        root_alter=root_alter,
        kind=spec.kind,
        kind_text=spec.kind_text,
        kind_text_explicit=spec.kind_text_explicit,
        bass_step=bass_step,
        bass_alter=bass_alter,
    )
