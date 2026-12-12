"""同一起拍的事件共享横向位置，分别记录音高与装饰音的墨迹区域。"""

from __future__ import annotations

from fractions import Fraction

from ....config.settings import MIDI_TICKS_PER_BEAT
from ....domain.playback_timeline import to_tick
from ....domain.voices import (
    LaneKey,
    lane_key,
)
from ....models.common.types import InstrumentProfile
from ....models.score import Event
from .attachments import dynamic_layout, slur_attachment_top
from .duration_layout import (
    _duration_extension_count,
    _duration_extension_start,
    duration_extension_y,
)
from .geometry import measure_event_layout
from .geometry_types import MarkLayout, PitchLayout
from .grace_layout import grace_layout
from .layout_types import _Anchor, _OpenSpanners, _PitchOverrides
from .mark_graphics import build_mark_graphic
from .mark_layout import mark_layouts
from .pitch_layout import (
    _accidental_glyph,
    _accidental_text,
    duration_dot_boxes,
    pitch_layouts,
)
from .pitch_offsets import _event_pitch_override
from .primitives import _circle, _line, _semantic_attrs, _text
from .scene import BBox, PublicationScene, SceneNode
from .spanners import _route_spanners
from .style import PublicationStyle
from .visual_events import _event_token


def _draw_event_group(
    scene: PublicationScene,
    style: PublicationStyle,
    events: list[tuple[int, Event]],
    event_positions: list[float],
    baseline_y: float,
    note_index: int,
    *,
    clip_right: float,
    note_groups: dict[Fraction, int] | None,
    playback_start: Fraction,
    target_key: str,
    tie_ends: dict[tuple[LaneKey, Fraction], Fraction],
    playback_tick_offset: int,
    part_index: int,
    spanners: _OpenSpanners,
    lane: LaneKey | None,
    measure_left: float,
    measure_right: float,
    subtext_offset: float,
    anchors: list[_Anchor],
    pitch_overrides: _PitchOverrides | None = None,
    instrument_profile: InstrumentProfile = "general",
) -> int:
    """按给定水平位置绘制一组事件（单线小节的全组，或复调小节的一条声线）。"""
    for event_pos, (_source_index, event) in enumerate(events):
        event_x = event_positions[event_pos]
        note_group = (
            note_groups.get(event.start or Fraction(0)) if note_groups else None
        )
        anchor, consumed = _draw_event(
            scene,
            style,
            event,
            event_x,
            baseline_y,
            note_index,
            right_limit=clip_right,
            note_group=note_group,
            playback_tick=playback_tick_offset
            + to_tick(
                playback_start + (event.start or Fraction(0)), MIDI_TICKS_PER_BEAT
            ),
            part_index=part_index,
            subtext_offset=subtext_offset,
            instrument_profile=instrument_profile,
            pitch_rows=_event_pitch_override(pitch_overrides, event),
            content_bounds=(
                (measure_left, measure_right)
                if style.measures_per_system
                else (
                    measure_left + style.barline_gutter,
                    measure_right - style.barline_gutter,
                )
            ),
        )
        anchor.onset = playback_start + (event.start or Fraction(0))
        anchor.key = target_key
        anchor.tie_end = tie_ends.get((lane_key(event), event.start or Fraction(0)))
        anchors.append(anchor)
        if consumed:
            note_index += 1
        _route_spanners(
            scene,
            spanners,
            anchor,
            measure_left,
            measure_right,
            style,
            lane=lane if lane is not None else lane_key(event),
        )
    return note_index


def _source_attributes(
    event: Event,
    bbox: BBox,
    source_ids: list[str],
    content_bounds: tuple[float, float] | None,
    *,
    pitched: bool,
    note_index: int,
    part_index: int,
    playback_tick: int | None,
    note_group: int | None,
) -> dict[str, str | float | int]:
    token = event.source_token or _event_token(event)
    attrs: dict[str, str | float | int] = {
        "class": "playback-note source-anchor" if pitched else "source-anchor",
        "data-note-token": token,
        "data-source-ids": " ".join(source_ids),
        "data-bbox": bbox.as_data(),
    }
    if source_ids:
        attrs["data-source-id"] = source_ids[0]
    if event.source_start_utf16 is not None:
        attrs["data-source-start-utf16"] = event.source_start_utf16
    if event.source_end_utf16 is not None:
        attrs["data-source-end-utf16"] = event.source_end_utf16
    if content_bounds is not None:
        attrs["data-content-start"] = content_bounds[0]
        attrs["data-content-end"] = content_bounds[1]
    if pitched:
        attrs["data-note-index"] = note_index
        attrs["data-part-index"] = part_index
        if playback_tick is not None:
            attrs["data-playback-tick"] = playback_tick
        if note_group is not None:
            attrs["data-note-group"] = note_group
    marks = list(
        dict.fromkeys([*event.articulations, *event.ornaments, *event.technical])
    )
    if marks:
        attrs["data-mark"] = " ".join(marks)
    if event.slide_direction:
        attrs["data-slide-direction"] = event.slide_direction
    for role, role_ids in sorted(event.source_roles.items()):
        if role_ids:
            attrs[f"data-source-role-{role}"] = " ".join(role_ids)

    return attrs


def _draw_note_or_rest(
    group: SceneNode,
    event: Event,
    style: PublicationStyle,
    x: float,
    y: float,
    source_ids: list[str],
    pitch_rows: tuple[PitchLayout, ...] | None,
) -> None:
    if event.kind == "rest" or not event.pitches:
        group.children.append(
            _text(
                "note",
                x,
                y,
                "0",
                style.note_size,
                anchor="middle",
                scale_x=style.note_width_scale,
                font=style.note_font_face,
                weight=style.note_font_weight,
                attrs=_semantic_attrs(
                    "note", event.source_roles.get("note", source_ids)
                ),
            )
        )
    else:
        rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
        for pitch_index, row in enumerate(rows):
            _draw_pitch(group, style, event, row, pitch_index, x, y + row.y)


def _draw_event(
    scene: PublicationScene,
    style: PublicationStyle,
    event: Event,
    x: float,
    y: float,
    note_index: int,
    *,
    right_limit: float | None = None,
    note_group: int | None = None,
    playback_tick: int | None = None,
    part_index: int = 0,
    subtext_offset: float = 0.0,
    content_bounds: tuple[float, float] | None = None,
    instrument_profile: InstrumentProfile = "general",
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> tuple[_Anchor, bool]:
    if event.kind == "extension":
        return _draw_extension_event(
            scene,
            event,
            style,
            x,
            y,
            right_limit=right_limit,
            content_bounds=content_bounds,
        )
    pitched = event.kind == "note" and bool(event.pitches)
    source_ids = list(
        dict.fromkeys(
            [
                *event.source_ids,
                *[pitch.source_id for pitch in event.pitches if pitch.source_id],
            ]
        )
    )
    event_layout = measure_event_layout(
        event, style, subtext_offset=subtext_offset, pitch_rows=pitch_rows
    )
    layout_box = event_layout.ink_box
    left, right, top, bottom = (
        layout_box.left,
        layout_box.right,
        layout_box.top,
        layout_box.bottom,
    )
    bbox = BBox(x + left, y + top, right - left, bottom - top)

    attrs = _source_attributes(
        event,
        bbox,
        source_ids,
        content_bounds,
        pitched=pitched,
        note_index=note_index,
        part_index=part_index,
        playback_tick=playback_tick,
        note_group=note_group,
    )
    group = SceneNode(
        "g",
        attrs,
        ink_boxes=tuple(
            BBox(
                x + part.ink_box.left,
                y + part.ink_box.top,
                part.ink_box.width,
                part.ink_box.height,
            )
            for part in event_layout.parts
        ),
    )

    _draw_note_or_rest(group, event, style, x, y, source_ids, pitch_rows)
    _draw_grace_notes(group, event, x, y, style)
    _draw_duration(group, event, x, y, style, right_limit=right_limit)
    if event.dynamic and (
        dynamic := dynamic_layout(event, style, pitch_rows=pitch_rows)
    ):
        group.children.append(
            _text(
                "dynamic",
                x + dynamic.x_offset,
                y + dynamic.baseline,
                event.dynamic,
                dynamic.size,
                anchor="middle",
                scale_x=dynamic.scale_x,
                font=dynamic.font,
                glyph_text=dynamic.glyph,
                attrs=_semantic_attrs("dynamic", event.source_roles.get("dynamic", [])),
            )
        )
    _draw_marks(
        group,
        event,
        x,
        y,
        style,
        instrument_profile=instrument_profile,
        pitch_rows=pitch_rows,
    )
    scene.add(group)
    scene.register_sources(source_ids, bbox)
    notation_boxes = tuple(
        box
        for part, box in zip(event_layout.parts, group.ink_boxes, strict=True)
        if part.role not in {"dynamic", "lyric"}
    )
    attachment_top = (
        slur_attachment_top(event, style, pitch_rows=pitch_rows)
        if event.tie_start or event.tie_stop or event.slur_start or event.slur_stop
        else None
    )
    return _Anchor(
        x,
        y,
        bbox,
        event,
        notation_boxes=notation_boxes,
        attachment_top=attachment_top,
        pitch_rows=pitch_rows,
    ), pitched


def _draw_extension_event(
    scene: PublicationScene,
    event: Event,
    style: PublicationStyle,
    x: float,
    y: float,
    *,
    right_limit: float | None = None,
    content_bounds: tuple[float, float] | None = None,
) -> tuple[_Anchor, bool]:
    """Draw one beat-slot extension dash centered on its beat anchor."""

    left = x - style.extension_line_length / 2
    right = x + style.extension_line_length / 2
    if right_limit is not None:
        right = min(right, right_limit)
    cy = y + duration_extension_y(style)
    top = cy - style.stroke_width / 2
    bottom = cy + style.stroke_width / 2
    bbox = BBox(left, top, max(0.0, right - left), bottom - top)
    attrs: dict[str, str | float | int] = {
        "class": "source-anchor",
        "data-note-token": event.source_token or "-",
        "data-bbox": bbox.as_data(),
    }
    if content_bounds is not None:
        attrs["data-content-start"] = content_bounds[0]
        attrs["data-content-end"] = content_bounds[1]
    group = SceneNode("g", attrs)
    if right > left:
        group.children.append(
            _line("extension-line", left, cy, right, cy, style.stroke_width)
        )
    scene.add(group)
    return _Anchor(x, y, bbox, event), False


def _draw_pitch(
    group: SceneNode,
    style: PublicationStyle,
    event: Event,
    row: PitchLayout,
    pitch_index: int,
    x: float,
    y: float,
) -> None:
    pitch = row.pitch
    role_note_ids = event.source_roles.get("note", [])
    # Text round-trips retain the ordered note-role provenance but not the
    # per-pitch fields. Recover the exact chord-tone mapping when it is complete.
    if pitch.source_id:
        note_ids = [pitch.source_id]
    elif len(role_note_ids) == len(event.pitches):
        note_ids = [role_note_ids[pitch_index]]
    else:
        note_ids = role_note_ids
    accidental_ids = event.source_roles.get("accidental", [])
    exact_accidental_ids = (
        [pitch.accidental_source_id]
        if pitch.accidental_source_id
        else (
            [accidental_ids[pitch_index]]
            if pitch_index < len(accidental_ids)
            else accidental_ids
        )
    )
    glyph_scale_x = style.chord_scale_x if row.chorded else 1.0
    glyph_scale_y = style.chord_scale_y if row.chorded else 1.0
    note_scale_x = glyph_scale_x * style.note_width_scale
    if row.accidental_box is not None:
        accidental = _accidental_text(pitch)
        glyph_box, size, face = _accidental_glyph(
            accidental, style, chorded=row.chorded
        )
        group.children.append(
            _text(
                "accidental",
                x + row.accidental_box.left - glyph_box.left,
                y - row.y + row.accidental_box.top - glyph_box.top,
                accidental,
                size,
                anchor="middle",
                scale_x=glyph_scale_x * style.accidental_width_scale,
                scale_y=glyph_scale_y,
                font=face,
                attrs=_semantic_attrs("accidental", exact_accidental_ids),
            )
        )
    group.children.append(
        _text(
            "note",
            x,
            y,
            str(max(0, min(7, pitch.degree))),
            style.note_size,
            anchor="middle",
            scale_x=note_scale_x,
            scale_y=glyph_scale_y,
            font=style.note_font_face,
            weight=style.note_font_weight,
            attrs=_semantic_attrs("note", note_ids),
        )
    )
    if pitch.octave:
        for box in row.octave_boxes:
            group.children.append(
                _circle(
                    "octave-dot",
                    x,
                    y + (box.top + box.bottom) / 2 - row.y,
                    (box.right - box.left) / 2,
                    fill=True,
                    attrs=_semantic_attrs("octave-dot", note_ids),
                )
            )


def _draw_duration(
    group: SceneNode,
    event: Event,
    x: float,
    y: float,
    style: PublicationStyle,
    *,
    right_limit: float | None = None,
) -> None:
    extensions = _duration_extension_count(event)
    extension_y = y + duration_extension_y(style)
    if extensions:
        extension_start = _duration_extension_start(event, style)
        for index in range(extensions):
            ex1 = x + extension_start + index * style.extension_line_step
            ex2 = ex1 + style.extension_line_length
            if right_limit is not None:
                ex2 = min(ex2, right_limit)
            if ex2 <= ex1:
                continue
            group.children.append(
                _line(
                    "extension-line",
                    ex1,
                    extension_y,
                    ex2,
                    extension_y,
                    style.stroke_width,
                )
            )
    for box in duration_dot_boxes(event, style):
        dot_x = x + (box.left + box.right) / 2
        radius = box.width / 2
        if right_limit is not None and dot_x + radius > right_limit:
            continue
        group.children.append(
            _circle(
                "rhythm-dot",
                dot_x,
                y + (box.top + box.bottom) / 2,
                radius,
                fill=True,
            )
        )


def _draw_grace_notes(
    group: SceneNode,
    event: Event,
    x: float,
    y: float,
    style: PublicationStyle,
) -> None:
    for position in ("before", "after"):
        layout = grace_layout(event, style, position)
        if layout is None:
            continue
        grace_group = SceneNode(
            "g",
            {
                "class": "grace-notes",
                "data-grace-position": position,
                "data-grace-count": len(layout.notes),
                "data-bbox": BBox(
                    x + layout.ink_box.left,
                    y + layout.ink_box.top,
                    layout.ink_box.width,
                    layout.ink_box.height,
                ).as_data(),
            },
        )
        for note in layout.notes:
            _draw_pitch(
                grace_group,
                layout.style,
                note.event,
                note.row,
                0,
                x + layout.offset_x + note.x,
                y + layout.baseline,
            )
        start, first_control, second_control, end = layout.connector_points
        grace_group.children.append(
            SceneNode(
                "path",
                {
                    "class": "grace-connector",
                    "d": (
                        f"M {x + start[0]:g} {y + start[1]:g} "
                        f"C {x + first_control[0]:g} {y + first_control[1]:g} "
                        f"{x + second_control[0]:g} {y + second_control[1]:g} "
                        f"{x + end[0]:g} {y + end[1]:g}"
                    ),
                    "stroke": "#171717",
                    "stroke-width": layout.connector_stroke_width,
                    "fill": "none",
                    "stroke-linecap": "round",
                },
            )
        )
        beam = layout.rhythm_box
        beam_y = y + (beam.top + beam.bottom) / 2
        line = _line(
            "duration-line grace-rhythm-line",
            x + beam.left,
            beam_y,
            x + beam.right,
            beam_y,
            beam.height,
        )
        line.attrs["stroke-linecap"] = "butt"
        grace_group.children.append(line)
        group.children.append(grace_group)


def _draw_marks(
    group: SceneNode,
    event: Event,
    x: float,
    y: float,
    style: PublicationStyle,
    *,
    instrument_profile: InstrumentProfile = "general",
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> None:
    layouts = mark_layouts(event, style, pitch_rows=pitch_rows)
    layouts_by_mark: dict[str, list[MarkLayout]] = {}
    for layout in layouts:
        layouts_by_mark.setdefault(layout.mark_id, []).append(layout)
    role_offsets = {"articulation": 0, "ornament": 0, "technical": 0}
    for mark_id, mark_group in layouts_by_mark.items():
        if mark_id in event.articulations or mark_id == event.articulation:
            role = "articulation"
        elif mark_id in event.ornaments:
            role = "ornament"
        else:
            role = "technical"
        role_ids = event.source_roles.get(role, [])
        role_index = role_offsets[role]
        exact_ids = [role_ids[role_index]] if role_index < len(role_ids) else role_ids
        role_offsets[role] += 1
        attrs = _semantic_attrs(role, exact_ids)
        for layout in mark_group:
            group.children.append(
                build_mark_graphic(
                    mark_id,
                    x + layout.x,
                    y + layout.y,
                    style,
                    role=role,
                    source_attrs=attrs,
                    content_height=layout.content_height,
                    instrument_profile=instrument_profile,
                )
            )
