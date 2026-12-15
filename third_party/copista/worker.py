"""Single-page-at-a-time ONNX worker. stdout carries JSON lines only."""

from __future__ import annotations
import json
import sys
from pathlib import Path
from contextlib import redirect_stdout
from typing import Any

CORE = Path(__file__).resolve().parent
MODELS, COMMON, ORT, CUDA = sys.argv[1:5]
sys.path[:0] = [str(CORE), str(CORE / "src"), COMMON, ORT]
from origins import bind  # noqa: E402
from ink import render  # noqa: E402
from PIL import Image  # noqa: E402
from copisteria import pipeline, write, detect  # noqa: E402
from adapter import load  # noqa: E402


def send(**event: Any) -> None:
    print(json.dumps(event, default=float), file=sys.__stdout__, flush=True)


def recognized(rd, mapped: set[int]):
    for sym in rd.layout.syms:
        if sym.synthetic:
            continue
        accepted = write._real(rd, sym.i)
        if not accepted and (sym.cand or sym.i in rd.tok) and sym.i not in mapped:
            continue
        name = write._cls(rd, sym.i) if accepted else sym.cls
        yield sym.i, name, sym.box, sym.p


def symbol(a: dict) -> str:
    if a["kind"] != "note":
        return a["typ"].upper() + "_REST"
    return {"half": "NOTEHEAD_VOID", "whole": "WHOLE_NOTE"}.get(
        a["typ"], "NOTEHEAD_BLACK"
    )


def candidates(a: dict) -> list:
    if a["kind"] != "note" or a["typ"] not in ("half", "quarter"):
        return []
    other = "quarter" if a["typ"] == "half" else "half"
    score = a["alts"].get("note_" + other, 0)
    if score < 0.01:
        return []
    return [dict(shape=symbol(dict(a, typ=other)), score=score, score_kind="onnx")]


def source(a: dict, path: str) -> dict:
    x, y, right, bottom = a["box"]
    w, h = right - x, bottom - y
    i = a["id"]
    return dict(
        source_id=f"s1:i{i}",
        inter_id=i,
        shape=symbol(a),
        grade=a["score"],
        bounds=dict(x=x, y=y, width=w, height=h),
        hit_path=path,
        musicxml_locator=dict(contains=f"n-s1-i{i}"),
        measure=dict(part_id=a["part"], number=a["number"]),
        candidates=candidates(a),
    )


def export(rd, dets, im, out: Path, version: str, weak) -> None:
    items = []
    original = write._note
    emit_direction = write._direction

    def direction(meas, d, staff_no):
        emit_direction(meas, d, staff_no)
        if len(d) == 5 and d[1] in ("dyn", "wedge"):
            meas[-1].set("origin", str(d[4]))

    def note(meas, event, *args, **kwargs):
        original(meas, event, *args, **kwargs)
        if event.si < 0:
            return
        sym = rd.layout.syms[event.si]
        if sym.synthetic:
            return
        i = len(items) + 1
        meas[-1].set("id", f"st__n-s1-i{i}")
        items.append(
            dict(
                id=i,
                si=event.si,
                origins=event.origins,
                dots=event.dots,
                tup=event.tup,
                copied=event.copied,
                box=sym.box,
                det=sym.det,
                score=sym.p,
                kind=event.kind,
                typ=event.typ,
                staff=sym.staff,
                alts=dets[sym.det]["alternatives"] if sym.det >= 0 else {},
            )
        )

    write._direction = direction
    write._note = note
    try:
        xml = write.write(rd, texts=None, image=im)
    finally:
        write._note = original
        write._direction = emit_direction
    mapped = {a["si"] for a in items}
    paths = dict.fromkeys(mapped, "")
    inspections = render(im, recognized(rd, mapped), out / "final.png", paths, weak)
    for mark in inspections:
        mark["attention"] = context(rd, mark["inter_id"])
    weak_marks = [m for m in inspections if m.get("low_confidence")]
    inspections = [m for m in inspections if not m.get("low_confidence")]
    xml, linked, inspections = bind(xml, items, inspections, rd.layout)
    elements = [source(a, paths[a["si"]]) for a in items if "part" in a] + linked
    for element, item in zip(elements, (a for a in items if "part" in a)):
        element["attention"] = context(rd, item["si"])
    inspections.extend(weak_marks)
    if not elements:
        raise ValueError("No musical symbols found")
    positions = []
    for j, staff in enumerate(rd.layout.staves):
        ids = {a["part"] for a in items if a["staff"] == j and "part" in a}
        if len(ids) == 1:
            positions.append(
                [
                    staff.system,
                    next(iter(ids)),
                    staff.x0 * 1000 / im.width,
                    staff.mid * 1000 / im.height,
                ]
            )
    sheet = dict(
        inspections=inspections,
        sheet_index=1,
        width=im.width,
        height=im.height,
        overlay_file="final.png",
        elements=elements,
    )
    data = dict(
        version=3,
        sheets=[sheet],
        recognizer="copista",
        release=version,
        device="cuda" if CUDA else "cpu",
        positions=positions,
    )
    (out / "score-link-map.json").write_text(
        json.dumps(data, default=float), encoding="utf8"
    )
    (out / "score.musicxml").write_text(xml, encoding="utf8")
    send(stage="final")


def context(rd, index: int) -> list[dict]:
    return [
        dict(
            shape=rd.layout.syms[i].cls,
            weight=weight,
            x=round(rd.layout.syms[i].box[0]),
            y=round(rd.layout.syms[i].box[1]),
        )
        for i, weight in rd.attn.get(index, [])
    ]


def serve() -> None:
    det, model = load(Path(MODELS), Path(CUDA) if CUDA else None)
    detect.Detector = lambda: det
    run = det.run_array
    send(stage="ready", settings=True, candidate_floor=True)
    for line in sys.stdin:
        job = json.loads(line)
        out = Path(job["directory"])
        path = out / "page.png"
        for cache in out.glob("page.dets_v7_*.json"):
            cache.unlink()
        first = True
        with Image.open(job["input"]) as raw:
            raw.convert("RGB").save(path)
        im = Image.open(path).convert("L")

        def detect_page(*args, **kwargs):
            nonlocal first
            rows = run(
                *args,
                **kwargs,
                conf=job.get("confidence", 5) / 100,
                cand_conf=job.get("candidate_floor", 1) / 100
                if job.get("candidates")
                else None,
            )
            stage = "detect" if first else "refine"
            first = False
            marks = (
                (i, row["cls"], row["xyxy"], row["conf"]) for i, row in enumerate(rows)
            )
            render(im, marks, out / (stage + ".png"))
            send(stage=stage)
            return rows

        det.run_array = detect_page
        dets = pipeline.detections(path)
        rd = pipeline.read_revised(
            dets,
            *im.size,
            model,
            device="cuda" if CUDA else "cpu",
            attention=job.get("attention", False),
            image=im,
        )
        render(im, recognized(rd, set()), out / "context.png")
        send(stage="context")
        weak = (
            (i, r["cls"], r["xyxy"], r["conf"])
            for i, r in enumerate(det.candidates, len(rd.layout.syms))
        )
        export(rd, dets, im, out, job["version"], weak)
        send(stage="done")


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        try:
            serve()
        except Exception as exc:
            send(error=str(exc))
            raise
