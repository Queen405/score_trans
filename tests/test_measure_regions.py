from __future__ import annotations

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageDraw

from score_trans.services.overlay.measure_regions import read_measure_regions


def test_omr_stacks_include_full_rest_grand_staff_and_detached_arc(
    tmp_path: Path,
) -> None:
    path = tmp_path / "score.omr"
    image = Image.new("L", (400, 320), 255)
    draw = ImageDraw.Draw(image)
    for y in (30, 130, 210):
        for line in range(y, y + 41, 10):
            draw.line((20, line, 380, line), fill=0)
    draw.rectangle((90, 40, 110, 45), fill=0)
    draw.arc((70, 250, 150, 270), 0, 180, fill=0)
    binary = BytesIO()
    image.save(binary, format="PNG")

    def staff(y: int) -> str:
        return f'<staff><lines><line><point y="{y}"/><point y="{y + 40}"/></line></lines></staff>'

    with ZipFile(path, "w") as archive:
        archive.writestr("sheet#1/BINARY.png", binary.getvalue())
        archive.writestr(
            "sheet#1/sheet#1.xml",
            f"""<sheet><picture width="400" height="320"/><scale><interline main="10"/></scale>
            <system><stack id="1" left="20" right="200"/><stack id="2" left="200" right="380"/>
            <part id="1">{staff(30)}</part><part id="2">{staff(130)}{staff(210)}</part></system></sheet>""",
        )
    rest, _, piano, last = read_measure_regions(path)
    assert rest.x <= 20 and rest.x + rest.width >= 200
    assert rest.y < 30 and 70 < rest.y + rest.height < 130
    assert piano.y > 70 and piano.y < 130 and piano.y + piano.height > 270
    assert (last.part_id, last.number) == ("P2", "2")
