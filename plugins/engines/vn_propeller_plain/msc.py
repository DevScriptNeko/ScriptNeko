# SPDX-License-Identifier: GPL-3.0-only
"""Plain mode-1 Propeller MSC text with native label-table relocation."""

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_propeller_plain:msc'
CONFIG = {'variant': 'propeller-msc-v1-tokyo-babel-en-cp932'}
CONFIG_SPLIT_VOICE = {'variant': 'propeller-msc-v1-tokyo-babel-en-native-multipart-voice'}
MAX_FILE = 8 * 1024**2
MAX_TEXT = 65536
U32 = Struct('<I')
LABEL = Struct('<BII')
MESSAGE = 0x0500
CHOICE = 0x0212
VOICE = 0x0602
VOICE_CONTINUATION = 0x060A
VOICE_PATH = re.compile(rb'v\\([A-Z]{3,4})[0-9]+\.ogv\Z')
CONTROLS = re.compile(r'<[^<>\r\n]{0,128}>|[<>]|_[A-Za-z]')
# Native voice prefix remains the identity. Only uniquely matching names
# on the publisher's official cast page get a display name.
CAST = {
    b'ADA': 'Adam', b'AST': 'Astaroth', b'EVE': 'Eve', b'LIL': 'Lilith',
    b'RAD': 'Raziel', b'SAM': 'Samael', b'SET': 'Tendou Setsuna', b'SOR': 'Sorami',
}

# Consecutive fixed argument byte counts; -1 denotes a u32-framed string.
# Qualified commands are the ones present in the exact local mode-1 edition.
SHAPES = {
    (): '0004 0006 0009 000b 000c 000d 000e 000f 0012 0013 0014 0030 0032 0035 0506 0603 0607 060d',
    (1,): '0007 000a 0016 0036 0505',
    (2,): '011a 0507',
    (5,): '0002 0003 0010 0011 0017 0034 0102 010f 0111 0114 0302 0601 0606 0608 0609',
    (6,): '0005 010c 011b 0202 0217 0401 0402 0605',
    (10,): '0105 0106 0107 010a 0204 0206 0207 020d 020e 020f 0213 0403 0404 0503 0504',
    (11,): '0000 0400 0037 011c 011d 0301 060b',
    (12,): '0020',
    (15,): '0201 0205 020a 0210 0211',
    (16,): '0110',
    (17,): '0001',
    (20,): '0208 020b 0215 060c',
    (21,): '010e 020c',
    (25,): '0113 0203',
    (30,): '0209',
    (35,): '0108 0112 0502',
    (40,): '0501',
    (-1,): '0008 0100 0118 0602 060a',
    (1, -1): '0101 0104 0115',
    (4, -1, -1): '0103',
    (5, -1): '0200 0500 0604',
    (5, -1, -1): '010d',
    (5, -1, 6): '0300',
    (5, -1, 16): '0214',
    (5, -1, 20): '0216',
    (10, -1): '010b',
    (25, -1): '0212',
    (-1, 1): '0303',
    (-1, 6): '0600',
    (-1, -1): '0117 011e',
    (-1, -1, -1, 1): '0109',
}
OPS = {int(op, 16): shape for shape, names in SHAPES.items() for op in names.split()}


def fail(code, message):
    raise FormatError(code, message)


def number(raw, pos):
    if pos + 4 > len(raw):
        fail('truncated', 'MSC offset or length field is incomplete')
    return U32.unpack_from(raw, pos)[0]


def bounded_text(value):
    return bool(value.strip()) and not any(ord(c) < 32 or c in '\x7f\x85\u2028\u2029' for c in value)


@dataclass(frozen=True)
class Layout:
    code: int
    destinations: tuple
    text: tuple


class TokyoBabelMsc:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact plain mode-1 Tokyo Babel MSC representation')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 16 <= len(raw) <= MAX_FILE or raw[:2] != b'\0\0':
            fail('variant', 'MSC requires a bounded plain mode-1 script')
        code = number(raw, 2)
        p = 6
        labels, destinations = [], []
        for _ in range(2):
            extent = number(raw, p)
            p += 4
            table_end = p + extent
            if extent % LABEL.size or not p <= table_end <= code <= len(raw) - 2:
                fail('layout', 'MSC native label table exceeds its bounds')
            known = set()
            while p < table_end:
                flag, label, destination = LABEL.unpack_from(raw, p)
                if flag:
                    fail('layout', 'MSC native label record has an unknown flag')
                known.add(label)
                destinations.append((p + 5, destination))
                p += LABEL.size
            labels.append(known)
        if p != code:
            fail('layout', 'MSC code start differs from its native header')
        units, text, boundaries = [], [], set()
        target_positions = {destination for _, destination in destinations}
        actor = None
        pending_voice = None
        n = 0
        while p < len(raw):
            if p + 2 > len(raw):
                fail('truncated', 'MSC command is incomplete')
            start = p
            boundaries.add(start - code)
            opcode = int.from_bytes(raw[p:p + 2], 'big')
            shape = OPS.get(opcode)
            if shape is None:
                fail('opcode', 'MSC command is outside the qualified mode-1 map')
            p += 2
            arguments = p
            strings = []
            for width in shape:
                if width >= 0:
                    p += width
                    continue
                length = number(raw, p)
                if length > MAX_TEXT or p + 4 + length > len(raw):
                    fail('layout', 'MSC string exceeds its native bounds')
                strings.append((p, p + 4 + length))
                p += 4 + length
            if p > len(raw):
                fail('truncated', 'MSC fixed operands are incomplete')
            if opcode in (0x0001, 0x0002, CHOICE):
                delta, table = {0x0001: (13, 0), 0x0002: (1, 0), CHOICE: (21, 1)}[opcode]
                if number(raw, arguments + delta) not in labels[table]:
                    fail('layout', 'MSC branch or choice references an unknown native label')
            if opcode in (MESSAGE, CHOICE):
                position, end = strings[-1]
                try:
                    line = raw[position + 4:end].decode('cp932', errors='strict')
                except UnicodeError as error:
                    raise FormatError('encoding', 'MSC displayed text must be CP932') from error
                if bounded_text(line):
                    speaker = actor if opcode == MESSAGE and start - code not in target_positions else None
                    units.append(Unit(f'msc-{n:06d}', line, speaker=speaker, order=len(units)))
                    text.append((position, end))
            prior_voice, pending_voice = pending_voice, None
            actor = None
            if opcode in (VOICE, VOICE_CONTINUATION):
                position, end = strings[0]
                match = VOICE_PATH.fullmatch(raw[position + 4:end])
                if match:
                    voice = match[1]
                    if opcode == VOICE:
                        pending_voice = voice
                    if (opcode == VOICE or (config == CONFIG_SPLIT_VOICE and prior_voice == voice
                                             and start - code not in target_positions)):
                        actor = CAST.get(voice, 'Voice ' + voice.decode('ascii'))
            n += 1
        boundaries.add(len(raw) - code)
        if target_positions - boundaries:
            fail('layout', 'MSC label target is not a native command boundary')
        return Document(ID, raw, tuple(units), Layout(code, tuple(destinations), tuple(text)))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'MSC rebuild requires a source snapshot and replacement mapping')
        baseline = self.parse(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'MSC source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'MSC replacement references an unknown displayed string')
        source = baseline.raw
        layout = baseline.state
        parts = []
        ends, displacements = [], [0]
        position = layout.code
        for unit, (start, end) in zip(baseline.units, layout.text, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if (type(target) is not str or not bounded_text(target)
                    or CONTROLS.findall(target) != CONTROLS.findall(unit.source)):
                fail('literal', 'MSC target must preserve original inline controls')
            try:
                encoded = target.encode('cp932', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'MSC target cannot be encoded as CP932') from error
            if len(encoded) > MAX_TEXT:
                fail('limit', 'MSC replacement exceeds its native string bound')
            parts.extend((source[position:start], U32.pack(len(encoded)), encoded))
            ends.append(end - layout.code)
            displacements.append(displacements[-1] + len(encoded) + 4 - (end - start))
            position = end
        if not parts:
            return source
        if len(source) + displacements[-1] > MAX_FILE:
            fail('limit', 'MSC rebuilt script exceeds its native byte bound')
        header = bytearray(source[:layout.code])
        for at, target in layout.destinations:
            U32.pack_into(header, at, target + displacements[bisect_right(ends, target)])
        rebuilt = b''.join((header, *parts, source[position:]))
        fresh = self.parse(rebuilt, config)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'MSC rebuilt text or native speaker link differs')
        return rebuilt


class TokyoBabelMscMultipartVoice(TokyoBabelMsc):
    format_id = 'vn_propeller_plain:msc-multipart-voice'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG_SPLIT_VOICE:
            fail('config', 'Select the explicit Tokyo Babel native multipart voice representation')

    def parse(self, raw, config):
        from dataclasses import replace
        return replace(super().parse(raw, config), format_id=self.format_id)
