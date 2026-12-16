"""倚音按谱表与声线配对，不推进普通音符的游标。跨声线移动会切断连续后倚音的归属。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from ....models.score import (
    Event,
    JianpuPitch,
)
from ....utils.warnings import localized_warning

logger = logging.getLogger(__name__)
Lane = tuple[str, str]


@dataclass(slots=True)
class GraceNotes:
    pending: dict[Lane, list[JianpuPitch]] = field(default_factory=dict)
    principals: dict[Lane, Event] = field(default_factory=dict)
    trailing_lane: Lane | None = None

    def add(
        self, lane: Lane, grace: ET.Element, pitch: JianpuPitch | None, number: str
    ) -> None:
        after = grace.get("steal-time-previous") is not None or (
            grace.get("steal-time-following") is None and self.trailing_lane == lane
        )
        self.trailing_lane = lane if after else None
        if pitch is None:
            return
        if not after:
            self.pending.setdefault(lane, []).append(pitch)
        elif lane in self.principals:
            self.principals[lane].grace_after.append(pitch)
        else:
            localized_warning(
                logger,
                "warning.afterGrace",
                "小节 %s 后倚音缺少同声线主音",
                measure=number,
            )

    def attach(self, lane: Lane, event: Event) -> None:
        if event.kind == "note":
            event.grace_before.extend(self.pending.pop(lane, []))
            self.principals[lane] = event

    def finish(self, number: str) -> None:
        # 小节结束仍未遇到下一个主音的倚音，归到该声线最后一个主音。
        for lane, pitches in self.pending.items():
            if lane in self.principals:
                self.principals[lane].grace_after.extend(pitches)
            else:
                localized_warning(
                    logger,
                    "warning.grace",
                    "小节 %s 倚音缺少同声线主音",
                    measure=number,
                )
