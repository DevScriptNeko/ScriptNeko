# SPDX-License-Identifier: GPL-3.0-only
"""Editor attribution for the exact Steam Windows voice table. Never materialize it as a name."""
from dataclasses import replace
from hashlib import sha256
from .format import ARITY, SCENE_COUNT, members, read_var

STOCK_SCRIPT = 'cd195a9f8eb020ccd8320d477f640b8eaa8e184b06e6f349429d3e310506ab94'


def _direct_roles(script):
    # The language-independent script order is pinned. Alternate scripts keep
    # their own presentation metadata only, even when a command happens to fit.
    if sha256(script).hexdigest() != STOCK_SCRIPT:
        return {}
    roles = {}
    for scene in members(script, b'\x18\x22\x03\x0a', b'\x00\x2b\x01\x05', SCENE_COUNT, 1024**2):
        at, pending = 0, []
        while at < len(scene):
            opcode, at = read_var(scene, at)
            operands = []
            for _ in range(ARITY[opcode]):
                arg, at = read_var(scene, at, canonical=opcode in (10, 17))
                operands.append(arg)
            if opcode in (17, 25, 26, 71):
                pending.append((opcode, operands))
            if opcode == 10:
                # The exact direct voice/name pair excludes voice effects (25),
                # playback skip (71), playback groups 44/45 and special role 99.
                if (len(pending) == 2 and pending[0][0] == 26 and pending[1] == (17, [0])
                        and 0 <= pending[0][1][0] < 44):
                    roles[operands[0]-1] = pending[0][1][0]
                pending.clear()
    return roles


def editor_attribution(story):
    roles = _direct_roles(story.state.source_parts[1])
    return tuple(replace(unit, speaker=f'Voice role {roles[unit.order]:02d}')
                 if unit.speaker is None and unit.order in roles else unit
                 for unit in story.units)

