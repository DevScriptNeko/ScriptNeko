# SPDX-License-Identifier: GPL-3.0-only
"""Use the exact displayed stock names while retaining the native GSC operands."""

from dataclasses import replace

from .gahkthun_nameplates_data import NAMEPLATES
from .gahkthun_wait_speakers import ExactWaitSpeakerGsc


FORMAT = 'vn_liar_plain:gahkthun-stock-nameplate-speakers'


class ExactNameplateSpeakerGsc(ExactWaitSpeakerGsc):
    format_id = FORMAT

    def parse(self,raw,config):
        baseline = super().parse(raw,config)
        return replace(baseline,units=tuple(
            replace(unit,speaker=NAMEPLATES[unit.speaker]) if unit.speaker in NAMEPLATES else unit
            for unit in baseline.units))
