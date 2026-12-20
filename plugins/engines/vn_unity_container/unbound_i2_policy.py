"""Conservative I2 serialized-object research; not registered or shipped.

The layout is scoped to the locally observed, fully parsed Unity 2020.3 object.
No game methods, DLLs or generated TypeTrees are loaded or executed.
"""
from dataclasses import dataclass
import re
import struct

MAX_SIZE = 32 * 1024 * 1024
MAX_TERMS = 100_000
MAX_SLOTS = 64
BLOCKED = frozenset('@[]{}<>#%$\\|^~&')


SPEAKER_LABEL = re.compile(r'[A-Za-z][A-Za-z0-9_ -]{0,79}')


def speaker_label(name, description):
    if not name.rpartition('/')[2].startswith('SAY.'):
        return None
    label = description.removesuffix(' (AsftuCharacterName)')
    return label if SPEAKER_LABEL.fullmatch(label) else None


class Invalid(ValueError):
    pass


class Reader:
    def __init__(self, raw):
        if type(raw) is not bytes or not 32 <= len(raw) <= MAX_SIZE:
            raise Invalid('invalid input size')
        self.raw, self.at = raw, 0

    def take(self, n):
        if type(n) is not int or n < 0 or self.at + n > len(self.raw):
            raise Invalid('out of bounds')
        start = self.at; self.at += n
        return self.raw[start:self.at]

    def i32(self):
        return struct.unpack('<i', self.take(4))[0]

    def align(self):
        if any(self.take((-self.at) % 4)):
            raise Invalid('nonzero alignment')

    def boolean(self):
        if self.take(1) not in (b'\0', b'\1'):
            raise Invalid('invalid boolean')
        self.align()

    def string(self):
        start = self.at
        n = self.i32()
        if not 0 <= n <= 1_000_000: raise Invalid('string bound')
        try: value = self.take(n).decode('utf8', 'strict')
        except UnicodeError as error: raise Invalid('invalid UTF-8') from error
        self.align()
        return value, (start, self.at)

    def strings(self):
        count = self.i32()
        if not 0 <= count <= MAX_SLOTS: raise Invalid('array bound')
        return tuple(self.string() for _ in range(count))

    def flags(self):
        count = self.i32()
        if not 0 <= count <= MAX_SLOTS: raise Invalid('flag bound')
        self.take(count); self.align()
        return count


def plain(value):
    if type(value) is not str or not value or value != value.strip(): return False
    try: size = len(value.encode('utf8'))
    except UnicodeError: return False
    return size <= 1_000_000 and all(c.isprintable() and c not in BLOCKED for c in value)


@dataclass(frozen=True, slots=True)
class Term:
    key: str
    text: str
    span: tuple[int, int]
    editable: bool
    speaker: str | None = None


@dataclass(frozen=True, slots=True)
class Document:
    raw: bytes
    terms: tuple[Term, ...]
    en_slot: int


def parse(raw):
    r = Reader(raw)
    r.take(28)  # Unity MonoBehaviour header retained verbatim.
    r.string()  # Object name retained verbatim.
    for _ in range(3): r.boolean()
    count = r.i32()
    if not 0 <= count <= MAX_TERMS: raise Invalid('term count')
    records, names = [], set()
    for _ in range(count):
        name, _ = r.string()
        if not name or name in names: raise Invalid('missing or duplicate term')
        names.add(name)
        if r.i32() != 0: raise Invalid('non-text term')
        description, _ = r.string()
        values = r.strings()
        if not values or len(values) != r.flags(): raise Invalid('language/flag mismatch')
        r.i32()  # order
        if r.strings(): raise Invalid('touch-localized terms are unsupported')
        records.append((values, speaker_label(name, description)))
    r.boolean(); r.i32(); r.string()
    slots = r.i32()
    if not 1 <= slots <= MAX_SLOTS: raise Invalid('language count')
    codes = []
    for _ in range(slots):
        r.string(); code, _ = r.string(); r.take(1); r.align(); codes.append(code)
    if codes.count('en') != 1 or any(len(values) != slots for values, _ in records):
        raise Invalid('ambiguous English slot')
    slot = codes.index('en')
    r.boolean(); r.i32()
    for _ in range(4): r.string()
    r.i32(); r.i32(); r.take(4)
    assets = r.i32()
    if not 0 <= assets <= 10_000: raise Invalid('asset count')
    r.take(assets * 12); r.i32(); r.i32()
    if r.at != len(raw): raise Invalid('trailing or changed structure')
    terms = tuple(Term(f'term-{i:06d}', values[slot][0], values[slot][1],
                       plain(values[slot][0]), speaker)
                  for i, (values, speaker) in enumerate(records))
    return Document(raw, terms, slot)


def render(document, changes):
    if type(document) is not Document or parse(document.raw) != document or type(changes) is not dict:
        raise Invalid('modified snapshot or mapping')
    by_key = {term.key: term for term in document.terms}
    edits = []
    output_size = len(document.raw)
    for key, value in changes.items():
        if type(key) is not str or key not in by_key or not by_key[key].editable or not plain(value):
            raise Invalid('unknown or unsafe translation')
        term = by_key[key]
        if value == term.text: continue
        data = value.encode('utf8')
        replacement = struct.pack('<i', len(data)) + data + b'\0' * (-len(data) % 4)
        output_size += len(replacement) - (term.span[1] - term.span[0])
        if output_size > MAX_SIZE: raise Invalid('output limit')
        edits.append((term.span[0], term.span[1], replacement))
    if not edits: return document.raw
    out = bytearray(); pos = 0
    for begin, end, data in sorted(edits):
        if begin < pos: raise Invalid('overlapping replacement')
        out.extend(document.raw[pos:begin]); out.extend(data); pos = end
    out.extend(document.raw[pos:])
    if len(out) > MAX_SIZE: raise Invalid('output limit')
    output = bytes(out)
    verified = parse(output)
    if verified.en_slot != document.en_slot or len(verified.terms) != len(document.terms):
        raise Invalid('output shape changed')
    for old, new in zip(document.terms, verified.terms, strict=True):
        if new.text != changes.get(old.key, old.text): raise Invalid('noncanonical output')
    return output
