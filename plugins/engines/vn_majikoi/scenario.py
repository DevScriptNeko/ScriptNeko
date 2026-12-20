# SPDX-License-Identifier: GPL-3.0-only
"""Inert NeXAS instruction and string table selection for the observed Steam edition."""
from collections import Counter
import struct

from scriptneko.sdk import FormatError

MAX_BYTES = 16 * 1024**2
MAX_INSTRUCTIONS = 450000
MAX_STRINGS = 30000
U32 = struct.Struct('<I')
INSTRUCTION = struct.Struct('<II')
VAL, PARAM, CALL = 0, 5, 7
# Function numbers vary across NeXAS versions. Only these exact observed
# signatures from the profiled Steam build are selected.
MESSAGES = {
    (345, 4): ((0, 0, 1, 1), 3, 2),
    (346, 1): ((1,), 0, None),
    (168, 3): ((0, 1, 0), 1, None),
    (33, 1): ((1,), 0, None),
}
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


