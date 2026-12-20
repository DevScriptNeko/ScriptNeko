# SPDX-License-Identifier: GPL-3.0-only
"""Isolated and edition-pinned opt-in Edo display-label import."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json
import re
from struct import iter_unpack, pack_into, unpack, unpack_from

from .native_stcm import segments as audited_segments, text_value
from .dialogue import FixedControlDialogue, VARIANT as BASE_VARIANT
from .native_stcm import (
    IMMEDIATE_ZERO, STACK_FIRST, data, fail, instructions, literal_argument,
)


ID = 'vn_hakuoki_fixed_controls:edo-display-labels'
VARIANT = 'edo-steam-en-adjacent-display-labels-v1'
BASE = {'variant': BASE_VARIANT}
SAFE_NAME = re.compile(r"[A-Za-z][A-Za-z .'-]*[A-Za-z.]")
CHANNEL_ZERO = (0x80000000, IMMEDIATE_ZERO, IMMEDIATE_ZERO)
STORY_SHA = '53823c403abde5e7e3911e10ff16bb73eebc118215c86e78b029da1eeb55a788'


def scalar(raw, argument):
    value = data(raw, argument[0]) if argument[1:] == (IMMEDIATE_ZERO, IMMEDIATE_ZERO) else None
    return unpack('<I', value)[0] if value and len(value) == 4 else None


def literal_wrapper_roles(raw, rows):
    roles = {}
    for start, setup, dispatch, end, ret in zip(rows, rows[1:], rows[2:], rows[3:], rows[4:]):
        if (any(row.call for row in (start, setup, dispatch, end, ret))
                or (start.opcode, setup.opcode, dispatch.opcode, end.opcode, ret.opcode) != (17, 0xFFFFFF14, 550, 18, 0)
                or [scalar(raw, operand) for operand in start.args] != [0, 1]
                or len(setup.args) != 2 or setup.args[0] != CHANNEL_ZERO or scalar(raw, setup.args[1]) != 0
                or len(dispatch.args) != 8 or dispatch.args[1:3] != (CHANNEL_ZERO, STACK_FIRST)
                or end.args or ret.args):
            continue
        role = scalar(raw, dispatch.args[0])
        if role in (101, 201):
            roles[start.offset] = role
    prior_count = -1
    while prior_count != len(roles):
        prior_count = len(roles)
        for row, ret in zip(rows, rows[1:]):
            if (row.offset not in roles and row.call == 1 and row.args and row.args[0] == STACK_FIRST
                    and row.opcode in roles and not ret.call and ret.opcode == 0 and not ret.args):
                roles[row.offset] = roles[row.opcode]
    return roles


def adjacent_labels(raw):
    rows = instructions(raw)
    roles = literal_wrapper_roles(raw, rows)
    candidate_offsets = {row.offset for row in rows}
    possible_entries = {word for word, in iter_unpack('<I', raw[:len(raw) & ~3]) if word in candidate_offsets}
    labels = {}
    for name, message in zip(rows, rows[1:]):
        if (not name.call or not message.call or roles.get(name.opcode) != 201 or roles.get(message.opcode) != 101
                or name.end != message.offset or message.offset in possible_entries):
            continue
        label = literal_argument(raw, name)
        if not label or len(label) > 63 or not SAFE_NAME.fullmatch(label):
            continue
        text = literal_argument(raw, message)
        if text is not None and any(text_value(text[a:b].strip()) for a, b in audited_segments(text)):
            labels[message.offset] = label
    return labels


def project(document, labels):
    units = tuple(replace(unit, speaker=label) if (label := labels.get(int(unit.key.split('-')[1]))) else unit
                  for unit in document.units)
    return replace(document, format_id=ID, units=units)


def source_record(raw, base):
    """Metadata only. No game strings stored in the admission record."""
    return (sha256(raw[:112]).hexdigest(), sha256(raw).hexdigest(), len(raw),
            tuple((ref, unpack_from('<I', raw, ref)[0]) for ref, _, _ in base.state))


def qualified_records(path=None):
    if path is None:
        from .edo_source_admission import RECORDS_JSON
        raw = RECORDS_JSON.encode('ascii')
    else:
        raw = path.read_bytes()
    if not 0 < len(raw) <= 4 * 1024**2:
        fail('edition', 'Qualified Edo source index exceeds its explicit byte budget')
    data = json.loads(raw)
    if data['story_sha256'] != STORY_SHA or len(data['records']) != 56:
        fail('edition', 'Qualified Edo source index does not match its physical STORY carrier')
    result = []
    for record in data['records']:
        header, digest, size, references = record
        if (not re.fullmatch(r'[0-9a-f]{64}', header) or not re.fullmatch(r'[0-9a-f]{64}', digest)
                or type(size) is not int or not 128 <= size <= 8 * 1024**2
                or len(references) > 100000 or len({ref for ref, _ in references}) != len(references)
                or any(type(ref) is not int or type(pointer) is not int or ref % 4 or pointer % 4
                       or not 112 <= ref <= size - 4 or not 112 <= pointer <= size - 16
                       for ref, pointer in references)):
            fail('edition', 'Qualified Edo source index has invalid records')
        result.append((header, digest, size, tuple(tuple(entry) for entry in references)))
    if len({record[1] for record in result}) != 56:
        fail('edition', 'Qualified Edo source index contains duplicate script digests')
    return tuple(result)


class EdoDisplayLabels:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def __init__(self, source_records):
        self.source_pins = frozenset(record[1] for record in source_records)
        self.source_records = {}
        for header, digest, size, references in source_records:
            self.source_records.setdefault(header, []).append((digest, size, references))
        self.base = FixedControlDialogue()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'speaker_scope'}
                or config['variant'] != VARIANT or config['speaker_scope'] not in ('ordinary_dialogue', 'omit')):
            fail('config', 'Select an explicit English Edo display-label scope')

    def parse(self, raw, config):
        self.validate_config(config)
        base = self.base.parse(raw, BASE)
        source = raw if sha256(raw).hexdigest() in self.source_pins else self.canonical_source(raw, base)
        labels = adjacent_labels(source) if config['speaker_scope'] == 'ordinary_dialogue' else {}
        return project(base, labels)

    def canonical_source(self, raw, edited):
        family = sha256(raw[:112]).hexdigest()
        for digest, size, references in self.source_records.get(family, ()):
            if len(raw) <= size:
                continue
            native = bytearray(raw[:size])
            for offset, pointer in references:
                pack_into('<I', native, offset, pointer)
            original = bytes(native)
            if sha256(original).hexdigest() != digest:
                continue
            baseline = self.base.parse(original, BASE)
            if [unit.key for unit in baseline.units] != [unit.key for unit in edited.units]:
                continue
            changes = {before.key: after.source for before, after in zip(baseline.units, edited.units, strict=True)
                       if before.source != after.source}
            if self.base.render(baseline, changes, BASE) == raw:
                return original
        fail('edition', 'Edo script is outside the verified original or canonical native edit set')

    def render(self, document, translations, config):
        before = self.parse(document.raw, config)
        if before != document or before.state != document.state:
            fail('snapshot', 'Edo display-label import differs from canonical source')
        base = self.base.parse(document.raw, BASE)
        rebuilt = self.base.render(base, translations, BASE)
        if rebuilt == before.raw:
            return rebuilt
        recovered = self.parse(rebuilt, config)
        if [(unit.key, unit.speaker) for unit in recovered.units] != [(unit.key, unit.speaker) for unit in before.units]:
            fail('projection', 'Native write would change the bounded display-label projection')
        return rebuilt
