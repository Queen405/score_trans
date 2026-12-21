"""候选筛选和 MusicXML 修正使用同一组记号名称。"""

from __future__ import annotations

import re

ARTICULATIONS = {
    "STACCATO": "staccato",
    "STACCATO_BELOW": "staccato",
    "STACCATISSIMO": "staccatissimo",
    "ACCENT": "accent",
    "STRONG_ACCENT": "strong-accent",
    "TENUTO": "tenuto",
    "MARCATO": "strong-accent",
    "MARCATO_BELOW": "strong-accent",
    "STACCATISSIMO_BELOW": "staccatissimo",
}

ORNAMENTS = {
    "TR": "trill-mark",
    "MORDENT": "mordent",
    "MORDENT_INVERTED": "inverted-mordent",
    "TURN": "turn",
    "TURN_INVERTED": "inverted-turn",
    "TURN_UP": "turn",
    "TURN_SLASH": "turn",
}

PAUSES = {"BREATH_MARK": "breath-mark", "CAESURA": "caesura"}

_TAG_FAMILIES: dict[str, str] = {
    "head": "head",
    "unrecognized-head": "head",
    "rest": "rest",
    "alter": "accidental",
    "clef": "clef",
    "key": "key",
    "time-whole": "time",
    "time-custom": "time",
    "time-pair": "time",
    "dynamics": "dynamic",
    "dynamic": "dynamic",
    "wedge": "wedge",
    "articulation": "articulation",
    "ornament": "ornament",
    "fermata": "fermata",
    "pause": "breath",
    "breath-mark": "breath",
    "caesura": "breath",
    "slur": "slur",
    "tie": "slur",
    "tuplet": "tuplet",
    "fingering": "fingering",
    "plucking": "pluck",
    "bow": "bow",
    "arpeggiato": "arpeggio",
    "augmentation-dot": "dot",
    "pedal": "pedal",
}


# 音符和调号优先，避免把 KEY_SHARP_1 归入单个变音记号。
_RULES = (
    ("head", r"^(NOTEHEAD|WHOLE_NOTE|BREVE_NOTE|HALF_NOTE)"),
    ("rest", r"REST"),
    ("clef", r"CLEF"),
    ("key", r"^KEY_"),
    ("time", r"^(TIME_|COMMON_TIME|CUT_TIME)"),
    ("slur", r"SLUR|TIE"),
    ("tuplet", r"TUPLET"),
    ("dynamic", r"^DYNAMICS_|^(F|P|MP|MF|PP|PPP|SF|SFZ|FFFF)$"),
    ("fermata", r"FERMATA"),
    ("dot", r"AUGMENTATION_DOT|^DOT$|_DOT$"),
    ("articulation", r"MARCATO|ACCENT|STACCATO|STACCATISSIMO|TENUTO"),
    ("ornament", r"MORDENT|TURN|TRILL|^TR$"),
    ("pedal", r"PEDAL"),
    ("wedge", r"^(CRESCENDO|DIMINUENDO)$"),
    ("arpeggio", r"ARPEGGIO|^ARPEGGIATO$"),
    ("pluck", r"PLUCK|PLECTRUM"),
    ("bow", r"BOW|SCORDATURA"),
    ("fingering", r"FINGERING|^DIGIT_"),
    ("breath", r"BREATH|CAESURA|PAUSE"),
    ("accidental", r"SHARP|FLAT|NATURAL"),
)
_MATCHERS = tuple((family, re.compile(pattern)) for family, pattern in _RULES)


def accepts_candidate(tag: str, shape: str) -> bool:
    expected = _TAG_FAMILIES.get(tag)
    if expected is None:
        return True
    value = shape.upper()
    for family, pattern in _MATCHERS:
        if pattern.search(value):
            return family == expected
    return False
