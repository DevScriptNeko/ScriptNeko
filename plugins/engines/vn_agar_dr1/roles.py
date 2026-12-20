# SPDX-License-Identifier: GPL-3.0-only
"""Separate DR1 1312478 source-role reader. The original LIN codec stays intact."""

from dataclasses import replace
import struct
from . import texts as base

LIN = {"variant": "dr1-1312478-ordered-lin-fixed-v2"}
NAMES = base.NAMES
SLOTS = base.SLOTS
commands = base.commands

# DR1 Animation, Music, SFX A, Trial Camera, Screen Flash and Change UI.
# Do not cross Run Script, labels, jumps, tests or unknown instructions.
PRESENTATION = frozenset({0x06, 0x09, 0x0A, 0x14, 0x1F, 0x25})


def links(ops, count):
    original = base.links(ops, count)
    if ops is None:
        return original
    observed = base.links(
        [(op, args) for op, args in ops if op not in PRESENTATION], count
    )
    for row, (actor, kind) in original.items():
        base.require(row not in observed or observed[row][0] == actor)
        observed[row] = (actor, kind)
    return observed


class Lin(base.Lin):
    format_id = "vn_agar_dr1:lin-roles"
    settings = LIN

    def parse(self, raw, config):
        self.validate_config(config)
        document = base.Lin().parse(raw, base.LIN)
        limit = struct.unpack_from("<I", raw, 8)[0]
        roles = links(commands(raw, limit), struct.unpack_from("<I", raw, limit)[0])
        revised = []
        for unit in document.units:
            role = roles.get(int(unit.key[-6:]))
            if role:
                name = NAMES[SLOTS[role[0]]]
                base.require(unit.speaker in (None, name))
                if not unit.speaker:
                    unit = replace(unit, speaker=name)
            revised.append(unit)
        return base.Document(self.format_id, raw, tuple(revised), document.state)
