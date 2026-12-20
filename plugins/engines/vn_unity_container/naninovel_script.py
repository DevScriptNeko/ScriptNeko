"""Bounded plain Naninovel print literals using the native Unity type tree.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from json import dumps, loads
import re
import struct
import unicodedata

from scriptneko.sdk import Document, FormatError, GameAssetError, Unit

from .freeze import configuration, mapping
from .serialized import MAX_META, Reader
from .snapshot import same

FORMAT = 'vn_unity_container:naninovel-print-literals'
VARIANT = 'naninovel-2021-print-literals-v1'
MAGIC = b'SN-NANI-TREE-1\0'
MAX_BODY = 2 * 1024**2
MAX_SCHEMA = 2 * 1024**2
MAX_ARRAY = 20000
MAX_NODES = 50000
PRINT = ('PrintText', 'Naninovel.Commands', 'Elringus.Naninovel.Runtime')
AUTHOR = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,79}')
BREAKS = re.compile(r'\r\n|\n|\r')


def fail(code, message):
    raise FormatError(code, message)


def read_native_trees(index, member):
    state = index.state
    if state.format != 22 or state.unity_version != '2021.3.40f1':
        raise GameAssetError('variant', 'Unsupported Naninovel SerializedFile variant')
    reader = Reader(state.metadata, state.header_size)
    reader.zero_string(64)
    reader.number('i')
    if not reader.boolean():
        raise GameAssetError('metadata', 'Naninovel requires embedded type trees')

    def tree(reference):
        kind = reader.number('i')
        reader.boolean()
        script = reader.number('h')
        if (reference and script >= 0) or (not reference and kind == 114):
            reader.take(16)
        reader.take(16)
        count, size = reader.count(MAX_NODES), reader.count(MAX_META)
        records = reader.take(count * 32)
        strings = reader.take(size)

        def text(offset):
            if offset & 0x80000000:
                return f'#{offset & 0x7FFFFFFF}'
            try:
                return strings[offset:strings.index(b'\0', offset)].decode('utf8')
            except (ValueError, UnicodeError) as error:
                raise GameAssetError('metadata', 'Invalid Naninovel type tree string') from error

        nodes = [(level, text(t), text(name), extent, bool(flags & 0x4000))
                 for _, level, _, t, name, extent, _, flags, _ in struct.iter_unpack('<hBBIIiiiQ', records)]
        if reference:
            try:
                key = tuple(reader.zero_string().decode('utf8') for _ in range(3))
            except UnicodeError as error:
                raise GameAssetError('metadata', 'Invalid Naninovel managed type name') from error
            return key, nodes
        reader.take(4 * reader.count())
        return kind, nodes

    main = None
    for type_id in range(reader.count()):
        kind, nodes = tree(False)
        if type_id == member.state.type_id and kind == 114:
            main = nodes
    if main is None:
        raise GameAssetError('metadata', 'Naninovel script type is absent')
    for _ in range(reader.count()):
        reader.align()
        reader.take(24)
    for _ in range(reader.count()):
        reader.take(4)
        reader.align()
        reader.take(8)
    for _ in range(reader.count()):
        reader.zero_string()
        reader.take(20)
        reader.zero_string()
    refs = [tree(True) for _ in range(reader.count(512))]
    data = dumps((main, refs), ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if not 0 < len(data) <= MAX_SCHEMA:
        raise GameAssetError('limit', 'Naninovel schema exceeds its projection budget')
    return MAGIC + struct.pack('<I', len(data)) + data


@dataclass(frozen=True)
class Cell:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Span:
    key: str
    cell: Cell


@dataclass
class Node:
    kind: str
    name: str
    size: int
    align: bool
    children: list


def structure(value, budget):
    if type(value) is not list or not value or len(value) > budget[0]:
        fail('schema', 'Invalid Naninovel tree extent')
    budget[0] -= len(value)
    stack = []
    for item in value:
        if type(item) is not list or len(item) != 5:
            fail('schema', 'Invalid Naninovel tree node')
        level, kind, name, size, align = item
        if (type(level) is not int or not 0 <= level <= min(48, len(stack))
                or type(kind) is not str or type(name) is not str or not 0 < len(kind) <= 256
                or not 0 < len(name) <= 256 or type(size) is not int or not -1 <= size <= MAX_BODY
                or type(align) is not bool or (level == 0 and stack)):
            fail('schema', 'Invalid Naninovel node metadata')
        node = Node(kind, name, size, align, [])
        del stack[level:]
        if stack:
            stack[-1].children.append(node)
        else:
            root = node
        stack.append(node)
    return root


def read_projection(raw):
    if type(raw) is not bytes or not raw.startswith(MAGIC):
        fail('schema', 'Naninovel requires its native schema projection')
    start = len(MAGIC) + 4
    size = int.from_bytes(raw[len(MAGIC):start], 'little')
    if not 0 < size <= MAX_SCHEMA or not 1 <= len(raw) - start - size <= MAX_BODY:
        fail('limit', 'Naninovel document exceeds its schema or native byte budget')
    end = start + size
    try:
        data = loads(raw[start:end])
    except (ValueError, RecursionError) as error:
        raise FormatError('schema', 'Invalid Naninovel schema JSON') from error
    if type(data) is not list or len(data) != 2 or type(data[1]) is not list or len(data[1]) > 512:
        fail('schema', 'Invalid Naninovel schema tables')
    budget = [MAX_NODES]
    main = structure(data[0], budget)
    if main.kind != '#263' or [n.name for n in main.children][-2:] != ['lines', 'references']:
        fail('schema', 'Expected the native Naninovel Script root')
    refs = {}
    for row in data[1]:
        if type(row) is not list or len(row) != 2 or type(row[0]) is not list or len(row[0]) != 3:
            fail('schema', 'Invalid Naninovel managed type entry')
        if any(type(x) is not str or len(x) > 256 for x in row[0]):
            fail('schema', 'Invalid Naninovel managed type identity')
        key = tuple(row[0])
        if key in refs:
            fail('schema', 'Duplicated Naninovel managed type')
        refs[key] = structure(row[1], budget)
    return raw[:end], raw[end:], main, refs


class ScriptWalk:
    def __init__(self, body, refs):
        self.body, self.refs = body, refs
        self.pos = 0
        self.visits = 0
        self.prints = []

    def take(self, count):
        if not 0 <= count <= len(self.body) - self.pos:
            fail('bounds', 'Naninovel field exceeds native script extent')
        start = self.pos
        self.pos += count
        return self.body[start:self.pos]

    def integer(self, count=4):
        return int.from_bytes(self.take(count), 'little', signed=True)

    def count(self, maximum):
        count = self.integer()
        if not 0 <= count <= maximum:
            fail('limit', 'Naninovel array or string exceeds its item budget')
        return count

    def align(self):
        if any(self.take((-self.pos) % 4)):
            fail('metadata', 'Unknown Naninovel alignment bytes')

    def string(self):
        start = self.pos
        raw = self.take(self.count(MAX_BODY))
        self.align()
        try:
            return Cell(raw.decode('utf8'), start, self.pos)
        except UnicodeError as error:
            raise FormatError('encoding', 'Naninovel strings must be UTF-8') from error

    def registry(self):
        if self.integer() != 2:
            fail('schema', 'Unsupported Naninovel managed reference version')
        seen = set()
        for _ in range(self.count(MAX_ARRAY)):
            rid = self.integer(8)
            key = tuple(self.string().text for _ in range(3))
            if rid <= 0 or rid in seen or key not in self.refs:
                fail('schema', 'Invalid or unknown Naninovel managed reference')
            seen.add(rid)
            value = self.read(self.refs[key], 2)
            if key == PRINT:
                self.prints.append((rid, value))

    def read(self, node, depth):
        self.visits += 1
        if self.visits > 1_000_000 or depth > 64:
            fail('limit', 'Naninovel script traversal exceeds its work budget')
        if node.kind == 'ManagedReferencesRegistry':
            if depth == 1:
                self.registry()
            value = None
        elif node.kind == '#840':
            value = self.string()
        elif node.kind == '#49':
            if len(node.children) != 2 or node.children[0].size != 4:
                fail('schema', 'Invalid Naninovel array metadata')
            value = [self.read(node.children[1], depth + 1) for _ in range(self.count(MAX_ARRAY))]
        elif node.children:
            value = {}
            for child in node.children:
                if child.name in value:
                    fail('schema', 'Duplicate Naninovel native field')
                value[child.name] = self.read(child, depth + 1)
        elif 0 <= node.size <= 16:
            value = self.integer(node.size)
        else:
            fail('schema', 'Unqualified Naninovel type tree leaf')
        if node.align:
            self.align()
        return value


def plain(value):
    if type(value) is not str or not 0 < len(value) <= 65536 or not value.strip():
        return False
    breaks = BREAKS.findall(value)
    return (len(breaks) <= 64 and '\r' not in breaks
            and not any(c in '[]<>\\{}%#@|^~' or unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp')
                        for c in BREAKS.sub('', value)))


def literal(value):
    if not isinstance(value, dict) or value.get('hasValue') != 1:
        return None
    dynamic = value.get('dynamicValue')
    if not isinstance(dynamic, dict) or dynamic.get('Expressions') != {'#49': []}:
        return None
    dynamic_text = dynamic.get('ValueText')
    if type(dynamic_text) is not Cell or dynamic_text.text:
        return None
    cell = value.get('value')
    return cell if type(cell) is Cell else None


class NaninovelPrint:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid Naninovel print configuration') from error
        if dict(safe) != {'variant': VARIANT}:
            fail('config', 'Select the exact Naninovel print variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return self._parse(raw)

    @staticmethod
    def _parse(raw):
        _, body, main, refs = read_projection(raw)
        walker = ScriptWalk(body, refs)
        walker.read(main, 0)
        if walker.pos != len(body):
            fail('metadata', 'Unknown Naninovel trailing data')
        units, spans = [], []
        for rid, value in walker.prints:
            text = literal(value.get('Text'))
            if text is None or not plain(text.text):
                continue
            author = literal(value.get('AuthorId'))
            name = author.text if author is not None and AUTHOR.fullmatch(author.text) else None
            key = f'print-{rid}'
            units.append(Unit(key, text.text, speaker=name, order=len(units)))
            spans.append(Span(key, text))
        return Document(FORMAT, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, MAX_ARRAY)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid Naninovel target mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original Naninovel script')
        baseline = self._parse(document.raw)
        if not same(document, baseline):
            fail('snapshot', 'Naninovel script snapshot changed')
        known = {unit.key: unit.source for unit in baseline.units}
        if any(key not in known or not plain(value) or BREAKS.findall(value) != BREAKS.findall(known[key])
               for key, value in changes.items()):
            fail('literal', 'Naninovel replacements must preserve qualified literal layout')
        if all(value == known[key] for key, value in changes.items()):
            return baseline.raw
        projection, body, _, _ = read_projection(baseline.raw)
        parts, position, size = [], 0, len(body)
        for span in baseline.state:
            cell = span.cell
            replacement = changes.get(span.key, cell.text)
            if replacement == cell.text:
                continue
            raw = replacement.encode('utf8')
            native = struct.pack('<I', len(raw)) + raw + bytes((-len(raw)) % 4)
            size += len(native) - (cell.end - cell.start)
            if size > MAX_BODY:
                fail('limit', 'Edited Naninovel script exceeds its native byte budget')
            parts.extend((body[position:cell.start], native))
            position = cell.end
        parts.append(body[position:])
        output = projection + b''.join(parts)
        fresh = self._parse(output)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('metadata', 'Edited Naninovel script changed its print and author mapping')
        return output
