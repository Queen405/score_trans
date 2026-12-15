"""Bind confirmed ink to the events that survived Copisteria's rhythm repair."""

from __future__ import annotations

from collections import defaultdict
from xml.etree import ElementTree as ET

MARKS = {
    "artic_stacc": ("ar", "STACCATO"),
    "artic_stacciss": ("ar", "STACCATISSIMO"),
    "artic_ten": ("ar", "TENUTO"),
    "artic_marc": ("ar", "STRONG_ACCENT"),
    "artic_acc": ("ar", "ACCENT"),
    "artic_upbow": ("bo", "BOW_UP"),
    "artic_dnbow": ("bo", "BOW_DOWN"),
    "trill": ("or", "TR"),
    "mordent": ("or", "MORDENT"),
    "fermata": ("fe", "FERMATA"),
    "caesura": ("pa", "CAESURA"),
    "breath": ("pa", "BREATH_MARK"),
}
CURVES = {"ss": "s", "se": "s", "ts": "t", "te": "t"}


def _dot_links(marks: list, layout, staves: dict, notes: dict) -> dict:
    """Only link a single printed dot to a unique dotted event and vice versa."""
    matches = defaultdict(list)
    for mark in marks:
        if mark["shape"] != "dots_1":
            continue
        si = mark["inter_id"]
        sym = layout.syms[si]
        if sym.staff not in staves:
            continue
        spacing = layout.staves[sym.staff].sp
        candidates = []
        for item in staves[sym.staff]:
            _, y, right, bottom = item["box"]
            note = notes[item["id"]]
            if (
                item["dots"] == 1
                and len(note.findall("dot")) == 1
                and 0 < sym.cx - right < 2.5 * spacing
                and abs(sym.cy - (y + bottom) / 2) <= spacing
            ):
                candidates.append(note)
        if len(candidates) == 1:
            matches[candidates[0]].append(si)
    return {ids[0]: [("ad", note)] for note, ids in matches.items() if len(ids) == 1}


def _entry(mark: dict, index: int, code: str, shape: str, measure: dict) -> dict:
    return dict(
        mark,
        source_id=f"s1:i{index}",
        inter_id=index,
        shape=shape,
        musicxml_locator=dict(contains=f"{code}-s1-i{index}"),
        measure=measure,
    )


def _attach(mark: dict, index: int, targets: list, measures: dict) -> dict | None:
    name = mark["shape"]
    role = targets[0][0]
    code = CURVES.get(role, role)
    if code in ("s", "t"):
        if sorted(k for k, _ in targets) != [code + "e", code + "s"]:
            return None
        leaf = "slur" if code == "s" else "tied"
        if any(
            len(n.findall("notations/" + leaf)) != 1
            or n.find("notations/" + leaf).get("type")
            != ("start" if k.endswith("s") else "stop")
            for k, n in targets
        ):
            return None
        shape = "SLUR" if code == "s" else "TIE"
    elif len(targets) != 1:
        return None
    elif role == "mark" and name in MARKS:
        code, shape = MARKS[name]
    elif role == "a" and targets[0][1].find("accidental") is not None:
        shape = {"dsharp": "DOUBLE_SHARP", "dflat": "DOUBLE_FLAT"}.get(
            name[6:], name[6:].upper()
        )
    elif role == "ad":
        shape = "AUGMENTATION_DOT"
    elif role == "dy":
        shape = "DYNAMICS_" + name.split("_")[-1].upper()
    else:
        return None
    for k, node in targets:
        prefix = k if k in CURVES else code
        node.set("id", (node.get("id") or "st") + f"__{prefix}-s1-i{index}")
    return _entry(mark, index, code, shape, measures[targets[0][1]])


def bind(xml: str, items: list, marks: list, layout) -> tuple[str, list, list]:
    root = ET.fromstring(xml)
    notes, measures = {}, {}
    links = defaultdict(list)
    staves = defaultdict(list)
    for part in root.findall("part"):
        for measure in part.findall("measure"):
            loc = dict(part_id=part.get("id"), number=measure.get("number"))
            for n in measure.findall("note[@id]"):
                i = int(n.get("id").split("-i")[-1])
                a = items[i - 1]
                a.update(part=loc["part_id"], number=loc["number"])
                notes[i] = n
                measures[n] = loc
                if a["copied"]:
                    continue
                staves[a["staff"]].append(a)
                for role, si in a["origins"]:
                    links[si].append((role, n))
            for direction in measure.findall("direction[@origin]"):
                si = int(direction.attrib.pop("origin"))
                measures[direction] = loc
                links[si].append(
                    (
                        "dy"
                        if direction.find("direction-type/dynamics") is not None
                        else "wg",
                        direction,
                    )
                )
    links.update(_dot_links(marks, layout, staves, notes))
    linked, readonly = [], []
    for i, mark in enumerate(marks, len(items) + 1):
        si = mark["inter_id"]
        family = mark["shape"].split("_")[0]
        targets = links[si]
        if family == "curve" and targets:
            # A chord may cause the same curve to be considered as both tie and slur.
            valid = [
                (k, n)
                for k, n in targets
                if n.find(
                    "notations/"
                    + ("slur" if k.startswith("s") else "tied")
                    + "[@type='"
                    + ("start" if k.endswith("s") else "stop")
                    + "']"
                )
                is not None
            ]
            if valid:
                targets = valid
        entry = None
        if targets:
            if targets[0][0] == "wg":
                entry = _wedge(mark, i, targets, measures)
            else:
                entry = _attach(mark, i, targets, measures)
            mark["target_ids"] = list(
                dict.fromkeys(
                    n.get("id").split("__")[1].replace("n-s1-", "s1:")
                    for _, n in targets
                    if n.tag == "note"
                )
            )
        if entry:
            linked.append(entry)
        else:
            readonly.append(mark)
    return (
        xml[: xml.index("<score-partwise")] + ET.tostring(root, encoding="unicode"),
        linked,
        readonly,
    )


def _wedge(mark: dict, index: int, targets: list, measures: dict) -> dict | None:
    if len(targets) != 2:
        return None
    sides = {}
    for _, direction in targets:
        kind = direction.find("direction-type/wedge").get("type")
        sides["stop" if kind == "stop" else "start"] = direction
    if len(sides) != 2:
        return None
    for side, node in sides.items():
        node.set("id", f"st__wg-s1-i{index}-{side}")
    shape = sides["start"].find("direction-type/wedge").get("type").upper()
    return _entry(mark, index, "wg", shape, measures[sides["start"]])
