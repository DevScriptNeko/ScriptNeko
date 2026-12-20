# SPDX-License-Identifier: GPL-3.0-only
"""Read the documented Exoscript template tree, retaining byte extents for visible strings."""
from struct import unpack_from
from scriptneko.sdk import FormatError

MAX = 4 * 1024 * 1024


def check(ok, reason):
    if not ok:
        raise FormatError('exoscript', reason)


def span(value):
    """Encode the size prefix of a non-null BinaryWriter UTF-8 string."""
    out = bytearray()
    while value >= 128:
        out.append(128 | (value & 127))
        value >>= 7
    out.append(value)
    return bytes(out)


def encode(text):
    try:
        body = text.encode('utf8')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Unicode text') from exc
    check(0 < len(body) <= MAX, 'Invalid string length')
    return span(len(body)) + body


class Tree:
    def __init__(self, data):
        check(type(data) is bytes and 4 <= len(data) <= MAX, 'Unexpected EXOC size')
        self.data = data
        self.pos = self.nodes = 0
        self.fields = []
        self.roles = []
        self.conditions = 0

    def take(self, n):
        pos = self.pos
        self.pos += n
        check(self.pos <= len(self.data), 'Truncated EXOC')
        return pos

    def byte(self):
        return self.data[self.take(1)]

    def bit(self):
        n = self.byte()
        check(n <= 1, 'Invalid flag')
        return n

    def int32(self):
        return unpack_from('<I', self.data, self.take(4))[0]

    def count(self):
        n = self.int32()
        check(n <= 5000, 'Array too large')
        return range(n)

    def visit(self, depth):
        self.nodes += 1
        check(depth <= 96 and self.nodes <= 160000, 'Tree exceeds budget')

    def string(self):
        if not self.bit():
            return None
        before = self.pos
        size = 0
        for shift in range(0, 28, 7):
            octet = self.byte()
            size |= (octet & 127) << shift
            if octet < 128:
                break
        check(self.data[before:self.pos] == span(size), 'Invalid length')
        start = self.take(size)
        try:
            return self.data[start:self.pos].decode('utf8')
        except UnicodeError as exc:
            raise FormatError('encoding', 'EXOC requires UTF-8') from exc

    def leaf(self, kind):
        start = self.pos + 1
        value = self.string()
        return (kind, start, self.pos, value) if value and value.strip() else None

    def call(self):
        if self.bit():
            self.string()
            for _ in self.count():
                typ = self.byte()
                check(typ <= 2, 'Invalid argument')
                (self.bit, self.int32, self.string)[typ]()
            self.string()

    def requirement(self, depth):
        self.visit(depth)
        if not self.bit():
            return False
        self.take(8)
        self.string()
        self.bit()
        self.take(4)
        check(self.byte() <= 2, 'Invalid optional flag')
        self.string()
        typ = self.byte()
        check(typ <= 4, 'Invalid requirement')
        if typ < 4:
            (self.int32, self.bit, self.string, self.call)[typ]()
        self.take(4)
        self.call()
        self.take(4)
        self.string()
        for _ in self.count():
            self.requirement(depth + 1)
        return True

    def command(self, depth):
        self.visit(depth)
        if not self.bit():
            return None
        kind = self.int32()
        self.take(4)
        self.string()
        self.string()
        self.take(4)
        self.bit()
        value = self.string()
        self.call()
        conditional = self.requirement(depth + 1)
        other = self.command(depth + 1)
        return kind, value, conditional or other is not None

    def choice(self, depth):
        self.visit(depth)
        self.string()
        self.take(4)
        button = self.leaf('choice')
        body = self.leaf('line')
        for _ in self.count():
            self.requirement(depth + 1)
        ops = [self.command(depth + 1) for _ in self.count()]
        check(None not in ops, 'Empty command')
        # An explicit, unconditional speaker is authoritative within this
        # result only. Do not propagate across choices or infer from art.
        marks = [(i, v, cond) for i, (k, v, cond) in enumerate(ops) if k == 11]
        owner = None
        for _, name, cond in marks:
            if not cond:
                self.roles.append(name or 'none')
            else:
                self.conditions += 1
        if len(marks) == 1:
            i, name, cond = marks[0]
            if not cond and name and name != 'none' and not any(k == 10 for k, _, _ in ops[i + 1:]):
                owner = name
        if button:
            self.fields.append((*button, None))
        if body:
            self.fields.append((*body, owner))
        for _ in self.count():
            self.choice(depth + 1)

    def read(self):
        for _ in self.count():
            self.string()
            self.string()
            self.choice(0)
            self.string()
        check(self.pos == len(self.data), 'Unexpected EXOC tail')
        return self
