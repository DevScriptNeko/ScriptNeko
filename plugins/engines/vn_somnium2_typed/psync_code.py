# SPDX-License-Identifier: GPL-3.0-only
"""Read native compiled message calls from bounded local PsyncA scripts."""

from collections import defaultdict
import re

from scriptneko.sdk import GameAssetError

from .binary import Reader, Refused, inflate

MAX_VM = 2 * 1024**2
MAX_WIRE = 2 * 1024**2
MAX_BLOCKS = 64
MAX_ITEMS = 1000000
SCENE_KEY = re.compile(r'([A-Za-z0-9_]{1,128}):([0-9]{3}_[0-9]{3})\Z')
HEADER = {'version': 47, 'hash': 35880988}
TALK = 'Talk'


def fail(message):
    raise GameAssetError('variant', message)


def unwrap(raw):
    r = Reader(raw)
    n = r.size(r.marker(), 0x90, 0x92, 0x9f, {0xdc: 2})
    if not 2 <= n <= MAX_BLOCKS:
        raise Refused('script wrapper extent')
    tag = r.marker()
    length = r.integer(1) if tag == 0xc7 else 1 << (tag - 0xd4) if 0xd4 <= tag <= 0xd8 else 0
    if not 1 <= length <= 3 * MAX_BLOCKS or r.marker() != 98:
        raise Refused('script wrapper tag')
    metadata = Reader(r.take(length))
    sizes = []
    while metadata.pos < length:
        sizes.append(metadata.unsigned())
    if len(sizes) != n - 1 or not 0 < sum(sizes) <= MAX_VM:
        raise Refused('script uncompressed extent')
    raw = b''.join(inflate(r.bin(), size) for size in sizes)
    if r.pos != len(r.data):
        raise Refused('script wrapper tail')
    return raw


class VM(Reader):
    instruction_width = 3

    def __init__(self, data):
        super().__init__(data)
        self.remaining = MAX_ITEMS

    def value(self, depth=0, field=None):
        self.remaining -= 1
        if depth > 40 or self.remaining < 0:
            raise Refused('script metadata complexity')
        marker = self.marker()
        if marker <= 0x7f:
            return marker
        if marker >= 0xe0:
            return marker - 256
        if marker in (0xc0, 0xc2, 0xc3):
            return {0xc0: None, 0xc2: False, 0xc3: True}[marker]
        if 0xa0 <= marker <= 0xbf or marker in (0xd9, 0xda, 0xdb):
            self.pos -= 1
            return self.string()
        if 0xcc <= marker <= 0xd3:
            width = 1 << ((marker - 0xcc) % 4)
            return int.from_bytes(self.take(width), 'big', signed=marker >= 0xd0)
        if marker in (0xca, 0xcb):
            return self.take(4 if marker == 0xca else 8)
        if marker in (0xc4, 0xc5, 0xc6):
            self.pos -= 1
            return self.bin()
        if marker in (0xc7, 0xc8, 0xc9) or 0xd4 <= marker <= 0xd8:
            n = (self.integer(1 << (marker - 0xc7)) if marker <= 0xc9 else 1 << (marker - 0xd4))
            return self.marker(), self.take(n)
        if 0x80 <= marker <= 0x8f or marker in (0xde, 0xdf):
            count = self.size(marker, 0x80, 0x80, 0x8f, {0xde: 2, 0xdf: 4})
            if count > 10000:
                raise Refused('script map extent')
            result = {}
            for _ in range(count):
                key = self.value(depth + 1)
                if type(key) is not str or key in result:
                    raise Refused('script dictionary key')
                result[key] = self.value(depth + 1, key)
            return result
        count = self.size(marker, 0x90, 0x90, 0x9f, {0xdc: 2, 0xdd: 4})
        if count > self.remaining:
            raise Refused('script array extent')
        if field == 'codes':
            rows = []
            for _ in range(count):
                row = tuple(self.value(depth + 1) for _ in range(self.instruction_width))
                if any(type(x) is not int or not -32768 <= x <= 32767 for x in row):
                    raise Refused('script instruction shape')
                rows.append(row)
            return rows
        result = []
        for _ in range(count):
            start = self.pos
            value = self.value(depth + 1)
            if field == 'values' and self.data[start] == 0xe0:
                kind = self.value(depth + 1)
                if type(kind) is not int or not 0 <= kind <= 255:
                    raise Refused('script constant tag')
                value = (kind, self.value(depth + 1))
            result.append(value)
        return result


def load_code(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_WIRE:
        fail('PsyncA script exceeds its native byte bounds')
    try:
        header = VM(raw)
        facts = header.value()
        if (type(facts) is not dict or set(facts) != {'timeStamp', 'version', 'hash'}
                or any(facts[k] != v for k, v in HEADER.items())):
            raise Refused('script header')
        script = VM(unwrap(raw[header.pos:]))
        obj = script.value()
        if script.pos != len(script.data) or type(obj) is not dict or set(obj) != {'typeInfos'}:
            raise Refused('script body')
        return obj['typeInfos']
    except (Refused, UnicodeError) as error:
        raise GameAssetError('variant', 'PsyncA compiled script could not be structurally verified') from error


def constant(values, index):
    return values[index] if 0 <= index < len(values) else None


def tagged(value, tag, fields):
    if type(value) is tuple and len(value) == 2 and value[0] == tag:
        row = value[1]
        if type(row) is dict and set(row) == fields:
            return row
    return None


def speaker_links(raw, check=lambda: None):
    types = load_code(raw)
    if type(types) is not dict:
        fail('PsyncA script is missing its native type table')
    links = defaultdict(set)
    for record in types.values():
        check()
        if type(record) is not dict or type(record.get('values')) is not list or type(record.get('methods')) is not dict:
            fail('PsyncA script type lacks its native constants or method table')
        values = record['values']
        for method in record['methods'].values():
            if type(method) is not dict or type(method.get('codes')) is not list:
                fail('PsyncA method lacks its native instruction table')
            code = method['codes']
            for i, (op, symbol, argc) in enumerate(code):
                if (op not in (28, 29) or argc not in (2, 3, 4) or i <= argc
                        or constant(values, symbol) != TALK or i + 1 >= len(code) or code[i + 1] != (47, -1, -1)):
                    continue
                receiver, *arguments = code[i - argc - 1:i]
                if op == 29:
                    if receiver != (9, symbol, -1):
                        continue
                elif argc != 2 or receiver[0] != 2 or receiver[2] != -1 or type(constant(values, receiver[1])) is not str:
                    continue
                if any(arg[0] != 9 or arg[2] != -1 for arg in arguments):
                    continue
                role, text, *flags = (constant(values, a[1]) for a in arguments)
                if any(type(flag) is not bool for flag in flags):
                    continue
                actor = tagged(role, 23, {'type', 'value'})
                text = tagged(text, 12, {'text', 'label'})
                if (actor is None or actor['type'] != 'CharaId' or type(actor['value']) is not int
                        or text is None or text['text'] is not None or type(text['label']) is not str):
                    continue
                label = SCENE_KEY.fullmatch(text['label'])
                if label:
                    links[label.groups()].add(actor['value'])
    return links
