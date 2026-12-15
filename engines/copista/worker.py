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
from PIL import Image, ImageDraw  # noqa: E402
from copisteria import pipeline, write, detect  # noqa: E402
from adapter import load  # noqa: E402


def send(**event: Any) -> None:
    print(json.dumps(event, default=float), file=sys.__stdout__, flush=True)


def overlay(out: Path, size: tuple[int, int], boxes: list, stage: str) -> None:
    canvas = Image.new("RGBA", size)
    draw = ImageDraw.Draw(canvas)
    for box in boxes:
        draw.rectangle(box, fill=(0, 148, 178, 45), outline=(0, 117, 154, 220), width=2)
    canvas.save(out / (stage + ".png"))
    send(stage=stage)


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


def source(a: dict) -> dict:
    x, y, right, bottom = a["box"]
    w, h = right - x, bottom - y
    i = a["id"]
    return dict(
        source_id=f"s1:i{i}",
        inter_id=i,
        shape=symbol(a),
        grade=a["score"],
        bounds=dict(x=x, y=y, width=w, height=h),
        hit_path=f"M{x} {y}h{w}v{h}h{-w}Z",
        musicxml_locator=dict(contains=f"n-s1-i{i}"),
        measure=dict(part_id=a["part"], number=a["number"]),
        candidates=candidates(a),
    )


def export(rd, dets, im, out: Path, version: str) -> None:
    items = []
    original = write._note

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
                box=sym.box,
                det=sym.det,
                score=sym.p,
                kind=event.kind,
                typ=event.typ,
                staff=sym.staff,
                alts=dets[sym.det]["alternatives"] if sym.det >= 0 else {},
            )
        )

    write._note = note
    try:
        xml = write.write(rd, texts=None, image=im)
    finally:
        write._note = original
    from xml.etree import ElementTree as ET

    for part in ET.fromstring(xml).findall("part"):
        for measure in part.findall("measure"):
            for n in measure.findall("note[@id]"):
                items[int(n.get("id").split("-i")[-1]) - 1].update(
                    part=part.get("id"), number=measure.get("number")
                )
    elements = [source(a) for a in items if "part" in a]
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
    overlay(out, im.size, [a["box"] for a in items], "final")


def serve() -> None:
    det, model = load(Path(MODELS), Path(CUDA) if CUDA else None)
    detect.Detector = lambda: det
    run = det.run_array
    send(stage="ready")
    for line in sys.stdin:
        job = json.loads(line)
        out = Path(job["directory"])
        path = out / "page.png"
        with Image.open(job["input"]) as raw:
            raw.convert("RGB").save(path)
        im = Image.open(path).convert("L")

        def detect_page(*args, **kwargs):
            rows = run(*args, **kwargs)
            stage = "refine" if (out / "detect.png").exists() else "detect"
            overlay(out, im.size, [x["xyxy"] for x in rows], stage)
            return rows

        det.run_array = detect_page
        dets = pipeline.detections(path)
        rd = pipeline.read_revised(
            dets,
            *im.size,
            model,
            device="cuda" if CUDA else "cpu",
            attention=False,
            image=im,
        )
        overlay(
            out, im.size, [s.box for s in rd.layout.syms if not s.synthetic], "context"
        )
        export(rd, dets, im, out, job["version"])
        send(stage="done")


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        try:
            serve()
        except Exception as exc:
            send(error=str(exc))
            raise
