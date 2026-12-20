# SPDX-License-Identifier: GPL-3.0-only
"""Retain a local speaker when the following portrait uses the same ID."""

from . import roles
from . import texts as base
from dataclasses import replace
import struct

LIN = {"variant": "dr1-1312478-ordered-lin-fixed-v3"}


def links(ops, count):
    confirmed = roles.links(ops, count)
    if ops is None:
        return confirmed
    actor = None
    sprites = []
    voices = []
    for op, args in ops:
        if op in roles.PRESENTATION or op in (3, 0x3B):
            continue
        if op == 0x21:
            actor = args[0]
            sprites.clear()
            voices.clear()
            continue
        if op == 0x1E:
            sprites.append(args[1])
            continue
        if op == 8:
            voices.append(args[0])
            continue
        if (
            op == 2
            and actor in base.SLOTS
            and sprites == [actor]
            and voices in ([], [actor])
        ):
            row = int.from_bytes(args, "big")
            if row not in confirmed:
                confirmed[row] = (actor, "speaker_same_sprite")
        actor = None
        sprites.clear()
        voices.clear()
    return confirmed


class Lin(base.Lin):
    format_id = "vn_agar_dr1:lin-matched-roles"
    settings = LIN

    def parse(self, raw, config):
        self.validate_config(config)
        document = roles.Lin().parse(raw, roles.LIN)
        limit = struct.unpack_from("<I", raw, 8)[0]
        actors = links(
            base.commands(raw, limit), struct.unpack_from("<I", raw, limit)[0]
        )
        revised = []
        for unit in document.units:
            role = actors.get(int(unit.key[-6:]))
            if role:
                name = base.NAMES[base.SLOTS[role[0]]]
                base.require(unit.speaker in (None, name))
                if not unit.speaker:
                    unit = replace(unit, speaker=name)
            revised.append(unit)
        return base.Document(self.format_id, raw, tuple(revised), document.state)
