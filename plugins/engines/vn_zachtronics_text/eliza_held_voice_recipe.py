# SPDX-License-Identifier: GPL-3.0-only
"""Exact actor projection for the newer cumulative French and Japanese recipe."""

from dataclasses import replace
from hashlib import sha256
import json

from .csv_wire import rows
from .eliza_cumulative_frja import ElizaCumulativeStory, chapter_config
from .eliza_typed_continuation import key
from .eliza_visibility import ElizaVisibilityRoles
from .role_csv import unqualified


FORMAT = 'vn_zachtronics_text:eliza-frja-cumulative-held-voice-story'
HELD = (
    (6, 4563, 4567, 4570, 'Maya', '86443307f33d498cd13d8d8851f0a34110f4103d24845f0200d7e63fec5e074b'),
    (7, 2755, 2764, 2765, 'Soren', '8e959b0762386e4dc171f2bfa8ef723f373aa67526dbbdd4d7bbc208b389a1ea'),
    (7, 3132, 3135, 3136, 'Rae', '78039a60732c40040522806e4d41d1ca698b2bf8e691f66bce493a7f306f06b0'),
    (7, 5759, 5770, 5771, 'Darren', '532942e3dfcb4950569d23bced06b25aacf9cd3831a36f5a5d06da57348d242e'),
)


class ElizaHeldVoiceRoles(ElizaVisibilityRoles):
    def parse(self, raw, settings):
        document = super().parse(raw, settings)
        column = settings['text_column']
        cases = tuple(case for case in HELD if case[0] == column)
        scope = {ordinal for _, seed, _, end, _, _ in cases for ordinal in range(seed, end + 1)}
        native = {ordinal: cells for ordinal, cells in rows(document.state.text) if ordinal in scope}
        units = {unit.key: unit for unit in document.units}
        speakers = {}
        for _, seed, held, end, actor, pin in cases:
            path = tuple(range(seed, end + 1))
            anchor = units.get(key(seed))
            targets = tuple(key(ordinal) for ordinal in range(held + 1, end + 1))
            if (anchor is None or anchor.speaker != actor or key(held) in units
                    or not native.keys() >= set(path) or not unqualified(native[held][column].value)
                    or not all(target in units and units[target].speaker is None for target in targets)):
                continue
            native_roles = [(native[ordinal][0].value, native[ordinal][1].value) for ordinal in path]
            witness = sha256(json.dumps(native_roles, separators=(',', ':')).encode()).hexdigest()
            if witness == pin:
                speakers.update(dict.fromkeys(targets, actor))
        return replace(document, units=tuple(replace(unit, speaker=speakers[unit.key])
                       if unit.key in speakers else unit for unit in document.units))


class ElizaCumulativeHeldVoiceStory(ElizaCumulativeStory):
    format_id = FORMAT

    @staticmethod
    def base(locale):
        return ElizaHeldVoiceRoles(), chapter_config(locale)
