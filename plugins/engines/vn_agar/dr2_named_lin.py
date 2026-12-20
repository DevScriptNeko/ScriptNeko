# SPDX-License-Identifier: GPL-3.0-only
"""DR2 fixed LIN projection with the exact English nameplate roster."""

from dataclasses import replace
from struct import unpack_from

from .dr2_lin import Dr2FixedLin, OPERAND_WIDTHS, speaker_rows


# Display spellings independently read from the native English nameplates.
# IDs outside this exact panel retain their numeric native operands.
NAMEPLATES = {
    0:'Hajime Hinata', 1:'Nagito Komaeda', 2:'Byakuya Togami', 3:'Gundham Tanaka', 4:'Kazuichi Soda',
    5:'Teruteru Hanamura', 6:'Nekomaru Nidai', 7:'Fuyuhiko Kuzuryu', 8:'Akane Owari', 9:'Chiaki Nanami',
    10:'Sonia Nevermind', 11:'Hiyoko Saionji', 12:'Mahiru Koizumi', 13:'Mikan Tsumiki', 14:'Ibuki Mioda',
    15:'Peko Pekoyama', 16:'Monokuma', 17:'Monomi', 19:'Nekomaru Nidai', 22:'Byakuya Togami', 24:'Alter Ego',
}
FLAG_WIDTHS = {0x46:4,0x47:5,0x49:5,0x4A:5}
FLAG_END = b'\x70\x4d'


def flag_end(raw, start, limit, width):
    cursor = start
    while cursor+width+2 <= limit:
        cursor += width
        if raw[cursor:cursor+2]==FLAG_END:
            return cursor
        if raw[cursor] not in (6,7) or cursor-start>255:
            break
        cursor += 1
    return None


def instructions(raw, limit):
    result = []
    cursor = 16
    while cursor < limit:
        if limit-cursor<=3 and not any(raw[cursor:limit]):
            break
        if cursor+2>limit or raw[cursor]!=0x70:
            return None
        opcode = raw[cursor+1]
        start = cursor+2
        if opcode in FLAG_WIDTHS:
            end = flag_end(raw,start,limit,FLAG_WIDTHS[opcode])
            if end is None:
                return None
        elif opcode in OPERAND_WIDTHS:
            end = start+OPERAND_WIDTHS[opcode]
            if end>limit:
                return None
        else:
            return None
        result.append((opcode,raw[start:end]))
        cursor = end
    return result


class Dr2NamedLin(Dr2FixedLin):
    version = '1.1.0'

    def parse(self, raw, config):
        doc = super().parse(raw,config)
        if doc.state.native is None:
            return doc
        limit = unpack_from('<I',raw,8)[0]
        parsed = instructions(raw,limit)
        if parsed is None:
            return doc
        bound = speaker_rows(parsed,doc.state.native.state.row_count)
        if not bound:
            return doc
        units = []
        for unit in doc.units:
            slot = bound.get(int(unit.key.removeprefix('row-')))
            actor = NAMEPLATES.get(slot,str(slot)) if slot is not None else unit.speaker
            units.append(replace(unit,speaker=actor))
        return replace(doc,units=tuple(units))
