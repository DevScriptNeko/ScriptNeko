# SPDX-License-Identifier: GPL-3.0-only
"""Keep native MUSICUS! voice links through three verified graphics routines."""

from dataclasses import replace
from hashlib import sha256

from .cast_sce import MusicusCastSce, _aliases
from .sce import TEXT


FORMAT = 'vn_yox_plain:musicus-sce-character-symbols-graphics-routines'
LINKS = {
    'df6914e535eeffc4ec5b7c9d864d0d809d08c5150af43a2a01700146976c84a1': ('sce-000df2', 2),
    '69667fa83e00de8ab720b56572bb16013f73e9f0b340898382de4ff6e62375e7': ('sce-000377', 0),
    '244119833718657f932198dc1863ac3905543fed15bd53946a84fa5057e452c7': ('sce-000cb2', 29),
}


def code_pin(script):
    code = bytearray(script.code)
    for address, opcode, _ in script.rows:
        if opcode == TEXT:
            # Rendering appends a local text value and redirects this operand.
            code[address + 2:address + 6] = bytes(4)
    return sha256(code).hexdigest()


class MusicusGraphicsVoiceSce(MusicusCastSce):
    format_id = FORMAT

    def parse(self, raw, config):
        original = super().parse(raw, config)
        link = LINKS.get(code_pin(original.state[0]))
        if link is None:
            return replace(original, format_id=FORMAT)
        key, group = link
        name = _aliases(config)[f'{group:02d}']
        units = tuple(replace(unit, speaker=name) if unit.key == key and unit.speaker is None else unit
                      for unit in original.units)
        return replace(original, format_id=FORMAT, units=units)

