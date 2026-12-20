# SPDX-License-Identifier: GPL-3.0-only
"""Project exact English Edo speaker operands missed by the old name regex."""

from dataclasses import replace
from hashlib import sha256
import re
from struct import iter_unpack

from .edo_display_labels import BASE, SAFE_NAME, literal_wrapper_roles
from .native_stcm import instructions, literal_argument
from .protagonist_labels import EdoProtagonistLabels


NUMBERED = re.compile(r"[A-Za-z][A-Za-z .'-]*[A-Za-z] [1-9][0-9]?")


def label_class(value):
    if not value or len(value) > 63:
        return None
    trimmed = value.rstrip(' ')
    if value != trimmed and SAFE_NAME.fullmatch(trimmed):
        return 'outer_ascii_space', trimmed
    if NUMBERED.fullmatch(value):
        return 'numbered_display_role', value
    if SAFE_NAME.fullmatch(value):
        return 'fixed_control_editable_span', value
    return None


def exact_unassigned_operands(source, offsets):
    rows = instructions(source)
    roles = literal_wrapper_roles(source,rows)
    entries = {word for word, in iter_unpack('<I',source[:len(source) & ~3]) if word in offsets}
    found = {}
    for setter,message in zip(rows,rows[1:]):
        if (message.offset not in offsets or message.offset in entries or setter.end!=message.offset
                or not setter.call or not message.call or roles.get(setter.opcode)!=201 or roles.get(message.opcode)!=101
                or literal_argument(source,message) is None):
            continue
        raw = literal_argument(source,setter)
        qualified = label_class(raw)
        if qualified is not None:
            found[message.offset] = (*qualified,setter.offset,sha256(raw.encode()).hexdigest())
    return found


def offset(unit):
    return int(unit.key.split('-')[1])


class EdoNumberedLabels(EdoProtagonistLabels):
    format_id = 'vn_hakuoki_fixed_controls:edo-explicit-numbered-display-labels'

    def parse(self,raw,config):
        original = super().parse(raw,config)
        if config['speaker_scope']=='omit':
            return original
        source = raw if sha256(raw).hexdigest() in self.source_pins else self.canonical_source(raw,self.base.parse(raw,BASE))
        unassigned = {offset(unit) for unit in original.units if unit.speaker is None}
        linked = exact_unassigned_operands(source,unassigned)
        units = tuple(replace(unit,speaker=linked[offset(unit)][1]) if offset(unit) in linked else unit
                      for unit in original.units)
        return replace(original,units=units)
