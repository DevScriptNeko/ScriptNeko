# SPDX-License-Identifier: GPL-3.0-only
"""Inert NeXAS instruction and string table selection for the observed Steam edition."""
from collections import Counter
from collections.abc import Mapping
import re
import struct

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_nexas:literal-messages'
VARIANT = 'nexas-baldr-u32-pairs-single-properties-v1'
MAX_BYTES = 16 * 1024**2
MAX_INSTRUCTIONS = 250000
MAX_STRINGS = 20000
U32 = struct.Struct('<I')
INSTRUCTION = struct.Struct('<II')
VAL, PARAM, CALL = 0, 5, 7
# Function numbers vary across NeXAS versions. Only these exact observed
# signatures from the profiled Steam build are selected.
MESSAGES = {
    (345, 4): ((0, 0, 1, 1), 3, 2),
    (346, 1): ((1,), 0, None),
    (435, 6): ((0, 0, 0, 1, 1, 0), 4, 3),
}
CONTROL = re.compile(r'@(?:v[0-9]{8}(?:[abc](?=@|[^\x00-\x7f]))?(?![0-9])'
                     r'|[stw][0-9]{4}(?![0-9])|[mfi][0-9]{2}(?![0-9])|o[0-9]{3}(?![0-9])'
                     r'|[nkhdepla](?![0-9])|@)')


def fail(code, message, location=''):
    raise FormatError(code, message, location)


def count_at(raw, at, maximum):
    if at + 4 > len(raw):
        fail('truncated', 'NeXAS table lacks its count word')
    count, = U32.unpack_from(raw, at)
    if count > maximum:
        fail('limit', 'NeXAS table exceeds its declared entry budget')
    return count


def scan_strings(raw, at, count):
    spans = []
    for _ in range(count):
        end = raw.find(b'\0', at, min(at + 4096, len(raw)))
        if end < 0:
            fail('structure', 'NeXAS string lacks a bounded terminator')
        spans.append((at, end))
        at = end + 1
    return spans, at


def text_shape(text):
    tags = tuple(CONTROL.finditer(text))
    plain = CONTROL.sub('', text)
    if '@' in plain or any(ord(ch) < 32 or ord(ch) == 127 for ch in plain) or not plain.strip():
        return None
    return tuple(match[0] for match in tags)


def strings_and_calls(raw):
    if type(raw) is not bytes or not 16 <= len(raw) <= MAX_BYTES:
        fail('limit', 'NeXAS script exceeds its bounded input')
    instructions = count_at(raw, 0, MAX_INSTRUCTIONS)
    instruction_end = 4 + instructions * INSTRUCTION.size
    entries = count_at(raw, instruction_end, MAX_STRINGS)
    spans, after_text = scan_strings(raw, instruction_end + 4, entries)
    properties = count_at(raw, after_text, MAX_STRINGS)
    _, after_properties = scan_strings(raw, after_text + 4, properties)
    constants = count_at(raw, after_properties, MAX_STRINGS)
    if after_properties + 4 + constants * 68 != len(raw):
        fail('structure', 'NeXAS property and constants sections do not close at EOF')
    pairs = tuple(INSTRUCTION.iter_unpack(memoryview(raw)[4:instruction_end]))
    references = Counter()
    calls = {}
    ambiguous = set()
    speakers = set()
    for i, (opcode, value) in enumerate(pairs):
        if i and (opcode, value) == (PARAM, 1) and pairs[i - 1][0] == VAL:
            references[pairs[i - 1][1]] += 1
        if opcode != CALL:
            continue
        argc = value >> 16
        rule = MESSAGES.get((value & 0xFFFF, argc))
        if rule is None or i < 2 * argc:
            continue
        types, message, actor = rule
        args = pairs[i - 2 * argc:i:2]
        flags = pairs[i - 2 * argc + 1:i:2]
        if any(arg[0] != VAL or flag != (PARAM, expected) for arg, flag, expected in zip(args, flags, types)):
            continue
        text = args[message][1]
        speaker = args[actor][1] if actor is not None else None
        if text >= len(spans) or speaker is not None and speaker >= len(spans):
            continue
        if speaker is not None:
            speakers.add(speaker)
        if text in calls:
            ambiguous.add(text)
        else:
            calls[text] = speaker
    selected = tuple((text, speaker) for text, speaker in calls.items()
                     if text not in ambiguous and text not in speakers and references[text] == 1)
    return spans, selected


def decode_field(raw, span):
    field = raw[span[0]:span[1]]
    try:
        text = field.decode('cp932')
        return text if text.encode('cp932') == field else None
    except UnicodeError:
        return None


class NexasDialogue:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the qualified NeXAS Steam scenario variant')

    def parse(self, raw, config):
        self.validate_config(config)
        spans, selected = strings_and_calls(raw)
        units, positions = [], []
        for index, actor in selected:
            text = decode_field(raw, spans[index])
            if text is None or text_shape(text) is None:
                continue
            speaker = decode_field(raw, spans[actor]) if actor is not None else None
            if speaker and (len(speaker) > 160 or any(ord(ch) < 32 for ch in speaker)):
                continue
            units.append(Unit(f'string-{index}', text, speaker=speaker or None, order=len(units)))
            positions.append(spans[index])
        return Document(self.format_id, raw, tuple(units), tuple(positions))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            fail('contract', 'Expected a native NeXAS document and translation mapping')
        if not translations:
            return document.raw
        baseline = self.parse(document.raw, config)
        if baseline.units != document.units:
            fail('conflict', 'NeXAS projection differs from its original snapshot')
        fields = {u.key: (u, span) for u, span in zip(baseline.units, baseline.state)}
        if not set(translations) <= fields.keys():
            fail('key', 'Unknown native NeXAS string ID')
        replacements, size = [], len(document.raw)
        for key, target in translations.items():
            unit, (start, end) = fields[key]
            if type(target) is not str or len(target) > 4090 or text_shape(target) != text_shape(unit.source):
                fail('controls', 'Keep the original NeXAS control sequence and a nonempty line', key)
            try:
                encoded = target.encode('cp932')
            except UnicodeError as error:
                raise FormatError('encoding', 'Translation cannot use native NeXAS CP932', key) from error
            if len(encoded) > 4090 or encoded.decode('cp932') != target:
                fail('encoding', 'Translation cannot round-trip in the native NeXAS encoding', key)
            size += len(encoded) - (end - start)
            if size > MAX_BYTES:
                fail('limit', 'Rebuilt NeXAS script exceeds its bound', key)
            replacements.append((start, end, encoded))
        output = bytearray()
        position = 0
        for start, end, encoded in sorted(replacements):
            output.extend(document.raw[position:start])
            output.extend(encoded)
            position = end
        output.extend(document.raw[position:])
        return bytes(output)
