# SPDX-License-Identifier: GPL-3.0-only
"""DR2 fixed-byte text with conservative native speaker operands."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import Document, FormatError

from .lin_text import Lin2FixedText, VARIANT as FIXED_VARIANT


VARIANT = 'dr2-lin-fixed-table-and-adjacent-speaker-v1'
# Width facts from Spiral DR2.kt (f43cfdc8, GPLv3) and the independently
# maintained Opcode.cs DR2 table (02f7a5c5). No source implementation reused.
OPERAND_WIDTHS = {
    0x00:2, 0x01:4, 0x02:2, 0x03:1, 0x04:4, 0x05:2, 0x06:8,
    0x08:5, 0x09:3, 0x0A:3, 0x0B:2, 0x0C:2, 0x0D:3, 0x0E:2, 0x0F:3,
    0x10:3, 0x11:4, 0x14:6, 0x15:4, 0x19:5, 0x1A:0, 0x1B:5, 0x1C:0, 0x1E:5, 0x1F:7,
    0x20:5, 0x21:1, 0x22:3, 0x23:5, 0x25:2, 0x26:3, 0x27:1, 0x29:1, 0x2A:2, 0x2B:1,
    0x2C:2, 0x2D:12, 0x2E:5, 0x2F:10, 0x30:3, 0x32:1, 0x33:4, 0x34:2, 0x37:3,
    0x39:5, 0x3A:4, 0x3B:2, 0x3C:0, 0x3D:5, 0x3E:2, 0x4B:0, 0x4C:0, 0x4D:0,
}


def operations(raw, limit):
    instructions = []
    cursor = 16
    while cursor < limit:
        if limit-cursor<=3 and not any(raw[cursor:limit]):
            break
        if cursor+2>limit or raw[cursor]!=0x70:
            return None,'unframed'
        opcode = raw[cursor+1]
        if opcode not in OPERAND_WIDTHS:
            return None,f'unsupported_opcode_{opcode:02x}'
        end = cursor+2+OPERAND_WIDTHS[opcode]
        if end>limit:
            return None,'operand_crosses_text_directory'
        instructions.append((opcode,raw[cursor+2:end]))
        cursor = end
    return instructions,None


def speaker_rows(instructions, count):
    references = defaultdict(set)
    for order,(opcode,operands) in enumerate(instructions):
        if opcode==0x02:
            row = int.from_bytes(operands,'big')
            if row>=count:
                return None
            previous_opcode, previous_operands = instructions[order-1] if order else (None,())
            references[row].add(previous_operands[0] if previous_opcode==0x21 else None)
    return {row:next(iter(speakers)) for row,speakers in references.items()
            if len(speakers)==1 and None not in speakers and 255 not in speakers}


@dataclass(frozen=True)
class _Snapshot:
    digest: bytes
    native: Document | None


class Dr2FixedLin:
    api_version = 1
    format_id = 'vn_agar:dr2-fixed-lin'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.fixed = Lin2FixedText(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise FormatError('config','DR2 requires the reviewed LIN layout')

    def parse(self, raw, config):
        self.validate_config(config)
        self.fixed.check()
        if type(raw) is not bytes or not 12<=len(raw)<=4*1024**2:
            raise FormatError('bounds','DR2 LIN is outside its allowed size')
        kind,header,extent = unpack_from('<3I',raw)
        if kind==1 and header==12 and extent==len(raw):
            return Document(self.format_id,raw,(),_Snapshot(sha256(raw).digest(),None))
        base = self.fixed.parse(raw,{'variant':FIXED_VARIANT})
        instructions,_ = operations(raw,extent)
        bindings = speaker_rows(instructions,base.state.row_count) if instructions is not None else {}
        units = []
        for unit in base.units:
            ordinal = int(unit.key.removeprefix('row-'))
            native_id = (bindings or {}).get(ordinal)
            units.append(replace(unit,speaker=str(native_id)) if native_id is not None else unit)
        return Document(self.format_id,raw,tuple(units),_Snapshot(sha256(raw).digest(),base))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id!=self.format_id or not isinstance(translations,Mapping):
            raise FormatError('contract','DR2 render requires a parsed LIN document and a mapping of edits')
        canonical = self.parse(document.raw,config)
        if document.units!=canonical.units or document.state!=canonical.state:
            raise FormatError('snapshot','DR2 LIN proof or speaker operands changed before rendering')
        if canonical.state.native is None:
            if translations:
                raise FormatError('unknown_key','The DR2 command-only LIN has no editable text table')
            return canonical.raw
        return self.fixed.render(canonical.state.native,translations,{'variant':FIXED_VARIANT})
