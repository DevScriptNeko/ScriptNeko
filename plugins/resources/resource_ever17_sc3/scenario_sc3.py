# SPDX-License-Identifier: GPL-3.0-only
"""Restricted Ever17 local selection labels for the exact stock scenario code."""

import re
from struct import iter_unpack, pack, unpack_from

from . import core
from scriptneko.sdk import Document, Unit

from .glyphs import alphabet, encode_target
from .startup_sc3 import FORMAT, fail, pin


CONFIG = {'variant': 'ever17-18121027-scenario-selection-label-v1'}
LABEL = re.compile(r'[0-9]{2} [A-Z]{2}[A-Z0-9]{2,3}')
SELECT_FLOW = bytes.fromhex('011300002a2e002a2f002a28002a29011301011302')


def project(raw, admitted, checkpoint):
    if type(raw) is not bytes or not 16 <= len(raw) <= 1024**2:
        fail('scenario_member_extent')
    try:
        start, stop = core.header(raw[:12], len(raw))
        admission = admitted.get(pin(raw[:start]))
        if admission is None:
            fail('scenario_code_changed')
        script = core.scan(raw, check=checkpoint)
    except core.SC3Error:
        fail('scenario_invalid_index')
    if len(script.index.strings) != len(admission):
        fail('scenario_selection_table')
    units = {}
    mapping, _ = alphabet()
    for physical, region in zip(script.index.strings, script.regions):
        checkpoint()
        slot = physical.owner
        location = admission[slot]
        command = b'\x81\x00\x00\x01\x12\x01' + pack('<H', slot) + SELECT_FLOW
        if not 8 <= location < start or raw[location - 3:location - 3 + len(command)] != command:
            fail('scenario_native_selector')
        if physical.aliases != (slot,) or tuple(token.kind for token in region.tokens) != ('text', 'terminator'):
            fail('scenario_region_shape')
        literal, terminator = region.tokens
        if terminator.opcode != 255:
            fail('scenario_region_terminator')
        value = ''.join(mapping.get(code - 0x8000, '\x00')
                        for code, in iter_unpack('>H', raw[literal.start:literal.end]))
        if not LABEL.fullmatch(value):
            fail('scenario_label_shape')
        units[slot] = Unit(f'sc3-choice:{slot}', value, order=slot)
    return script, tuple(units[slot] for slot in range(len(units)))


def render(document, translations, admitted, checkpoint):
    if type(document) is not Document:
        fail('scenario_snapshot')
    script, units = project(document.raw, admitted, checkpoint)
    if document != Document(FORMAT, document.raw, units, script.digest) or document.state != script.digest:
        fail('scenario_snapshot')
    if set(translations) - {unit.key for unit in units}:
        fail('scenario_unknown_key')
    replacements = {}
    for unit in units:
        checkpoint()
        target = translations.get(unit.key, unit.source)
        if target != unit.source:
            if not isinstance(target, str) or not LABEL.fullmatch(target) or len(target) != len(unit.source):
                fail('scenario_label_shape')
            replacements[unit.order] = encode_target(target, ()) + b'\xff'
    return core.append_strings(document.raw, script, replacements, check=checkpoint)
