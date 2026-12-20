# SPDX-License-Identifier: GPL-3.0-only
"""Exact actor continuations across visibility cues and scene choice joins."""

from dataclasses import replace
from hashlib import sha256
import json

from scriptneko.sdk import FormatError

from .csv_wire import rows
from .eliza_role_continuation import SAFE_CONTROLS
from .eliza_typed_continuation import ExactStateContinuations, key


SLOTS = {3942: 3939, 3943: 3939, 4173: 4166, 4174: 4166}
VISIBILITY = frozenset(("Show Character", "Hide Character"))
GABRIEL_JOINS = ((4806, 20), (4832, 6), (4845, 4), (4863, 2), (4871, 9), (4888, 5))
GABRIEL_SCOPE = range(4799, 4894)
GABRIEL_STRUCTURE = '2e288538cc5cde524855f581df4ed5f6d31f80aaf2b68ea4c60e1fca46a672de'


class ElizaVisibilityRoles(ExactStateContinuations):
    format_id = 'vn_zachtronics_text:eliza-typed-and-visibility-roles'

    def parse(self, raw, settings):
        document = super().parse(raw, settings)
        columns, choice_scope = {}, []
        for ordinal, cells in rows(document.state.text):
            command, voice = cells[0].value, cells[1].value
            columns[ordinal] = command, voice
            if ordinal in GABRIEL_SCOPE:
                # Choice IDs and voice references are source metadata shared by all ten text columns.
                choice_id = cells[2].value if command == 'End Choice' else ''
                choice_scope.append((command, voice, choice_id))
        units = {unit.key: unit for unit in document.units}
        selected = {}
        for ordinal, seed in SLOTS.items():
            segment = {columns.get(index, (None, None))[0] for index in range(seed + 1, ordinal)}
            target = units.get(key(ordinal))
            anchor = units.get(key(seed))
            if (anchor is None or columns[seed][0] != 'Narrator' or anchor.speaker != 'Narrator'
                    or not segment & VISIBILITY or not segment <= SAFE_CONTROLS | VISIBILITY | {''}
                    or target is None or columns[ordinal] != ('', '') or target.speaker is not None):
                raise FormatError('identity', 'An exact visibility cue or narrator span differs.')
            selected[target.key] = anchor.speaker
        signature = sha256(json.dumps(choice_scope, separators=(',', ':')).encode('ascii')).hexdigest()
        if signature == GABRIEL_STRUCTURE:
            # Both alternatives at each verified join end with Gabriel, and End Choice preserves the actor.
            post_choice = tuple(key(ordinal) for join, count in GABRIEL_JOINS
                                for ordinal in range(join + 1, join + count + 1))
            if all(target in units and units[target].speaker is None for target in post_choice):
                selected.update(dict.fromkeys(post_choice, 'Gabriel'))
        return replace(document, units=tuple(replace(unit, speaker=selected[unit.key])
                       if unit.key in selected else unit for unit in document.units))
