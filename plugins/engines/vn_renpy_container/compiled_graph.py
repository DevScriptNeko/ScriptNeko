"""Own bounded protocol-2 symbolic data grammar, never a Python deserializer.

SPDX-License-Identifier: GPL-3.0-only
Original independent component MIT notice retained in LICENSE; added opaque
item recording uses GPL-3.0-only, see COPYING.md.

GLOBAL names and object operations become inert records. No name is resolved,
no class instantiated, no reducer/state method called. Original bytes remain
the only serialization; this module does not regenerate arbitrary objects.
"""
from dataclasses import dataclass, field
import math
import re
import struct

from scriptneko.sdk import Cancellation, FormatError

MAX_PICKLE = 64 * 1024**2
MAX_LITERAL = 1024**2
# The exact 6.99.14 corpus contains 500,679 bounded symbolic records.
# Keep a firm, small headroom rather than treating file size as a budget.
MAX_NODES = 510000
MAX_EDGES = 2000000
MAX_OPS = 4000000
MAX_STACK = 500000
MAX_MARKS = 1024
MAX_MEMO = 500000


def fail(code, message):
    raise FormatError(code, message)


@dataclass(slots=True)
class Node:
    kind: str
    value: object = None
    children: list = field(default_factory=list)
    state: int | None = None
    start: int = 0
    stop: int = 0
    items: list = field(default_factory=list)
    items_applied: bool = False


@dataclass(slots=True)
class Graph:
    nodes: list
    root: int
    incoming: list
    operations: int
    memo_count: int


class _Reader:
    def __init__(self, raw, cancellation, *, symbolic_items=False, ascii_int=False):
        if type(ascii_int) is not bool:
            fail('config', 'ASCII INT recording requires an exact boolean')
        self.symbolic_items = symbolic_items
        self.ascii_int = ascii_int
        self.raw, self.pos = raw, 2
        self.cancel = cancellation
        self.nodes, self.stack, self.marks, self.memo = [], [], [], {}
        self.edges, self.operations = 0, 0

    def take(self, size):
        if type(size) is not int or size < 0 or size > len(self.raw) - self.pos:
            fail('pickle_bounds', 'Compiled data instruction exceeds its bounded stream')
        value = self.raw[self.pos:self.pos + size]
        self.pos += size
        return value

    def number(self, code):
        return struct.unpack(code, self.take(struct.calcsize(code)))[0]

    def line(self):
        stop = self.raw.find(b'\n', self.pos, min(len(self.raw), self.pos + 1025))
        if stop < 0:
            fail('pickle_bounds', 'Compiled symbolic identifier exceeds 1024 bytes')
        return self.take(stop - self.pos + 1)[:-1]

    def integer_line(self):
        # This independently implemented narrow spelling is enabled only by
        # the qualified7.4.1 caller. Never delegate to a pickle runtime.
        stop = self.raw.find(b'\n', self.pos, min(len(self.raw), self.pos + 41))
        if stop < 0:
            fail('pickle_integer', 'ASCII INT requires LF within40 token bytes')
        token = self.take(stop - self.pos + 1)[:-1]
        if token in (b'00', b'01'):
            return 'bool', token == b'01'
        if re.fullmatch(rb'[+-]?(?:0|[1-9][0-9]*)', token) is None:
            fail('pickle_integer', 'ASCII INT requires a canonical signed decimal or exact boolean token')
        value = int(token, 10)
        if not -(1 << 127) <= value < (1 << 127):
            fail('limit', 'ASCII INT exceeds the existing signed128-bit integer range')
        return 'int', value

    def add(self, kind, value=None, children=(), start=0):
        if len(self.nodes) >= MAX_NODES:
            fail('limit', 'Compiled symbolic graph exceeds its node budget')
        index = len(self.nodes)
        node = Node(kind, value, [], None, start, self.pos)
        self.nodes.append(node)
        self.extend(index, children)
        return index

    def extend(self, index, children):
        if self.edges + len(children) > MAX_EDGES:
            fail('limit', 'Compiled symbolic graph exceeds its edge budget')
        self.nodes[index].children.extend(children)
        self.edges += len(children)

    def push(self, index):
        if len(self.stack) >= MAX_STACK:
            fail('limit', 'Compiled data stack exceeds its budget')
        self.stack.append(index)

    def pop(self):
        if not self.stack or self.stack[-1] is None:
            fail('pickle_stack', 'Compiled data has an invalid stack operation')
        return self.stack.pop()

    def top(self):
        if not self.stack or self.stack[-1] is None:
            fail('pickle_stack', 'Compiled data requires a stack value')
        return self.stack[-1]

    def group(self):
        if not self.marks:
            fail('pickle_stack', 'Compiled data has an unmatched mark')
        position = self.marks.pop()
        values = self.stack[position + 1:]
        del self.stack[position:]
        return values

    def run(self, frames=None):
        # Protocol 5 is opt-in. Track frame boundaries without allocating based on frame size.
        modern = frames is not None
        boundary = 0
        while self.pos < len(self.raw):
            self.cancel.check()
            self.operations += 1
            if self.operations > MAX_OPS:
                fail('limit', 'Compiled data exceeds its instruction budget')
            start = self.pos
            if boundary and start > boundary:
                fail('pickle_frame', 'Instruction crosses a frame boundary')
            if boundary == start:
                boundary = 0
            op = self.take(1)[0]
            if modern:
                if op == 149:  # FRAME
                    size = self.number('<Q')
                    if boundary or not 1 <= size <= len(self.raw) - self.pos:
                        fail('pickle_frame', 'Frame is nested or exceeds the input')
                    boundary = self.pos + size
                    frames.append((self.pos, boundary))
                    continue
                if op == 148:  # MEMOIZE
                    if len(self.memo) >= MAX_MEMO:
                        fail('pickle_memo', 'Too many object references')
                    self.memo[len(self.memo)] = self.top()
                    continue
                if op in (113, 114, 99, 84, 85):
                    fail('pickle_opcode', 'Mixed legacy encoding in a modern stream')
                if op == 147:  # STACK_GLOBAL is only a pair of inert strings.
                    name, module = self.pop(), self.pop()
                    parts = (module, name)
                    if any(self.nodes[i].kind != 'unicode' or not re.fullmatch(
                            r'[A-Za-z_][A-Za-z_0-9.]{0,255}', self.nodes[i].value) for i in parts):
                        fail('pickle_global', 'Expected bounded symbolic identifiers')
                    self.push(self.add('global', tuple(self.nodes[i].value for i in parts), parts, start))
                    continue
                if op == 143:  # EMPTY_SET
                    self.push(self.add('set', start=start))
                    continue
                if op == 144:  # ADDITEMS preserves references without calling a hash function.
                    values = self.group()
                    target = self.top()
                    if self.nodes[target].kind != 'set':
                        fail('pickle_stack', 'Expected a set record')
                    self.extend(target, values)
                    continue
            if op == 46:  # STOP
                if len(self.stack) != 1 or self.marks or self.pos != len(self.raw):
                    fail('pickle_stack', 'Compiled data requires one root and exact STOP EOF')
                incoming = [[] for _ in self.nodes]
                for parent, node in enumerate(self.nodes):
                    self.cancel.check()
                    for edge, child in enumerate(node.items):
                        self.cancel.check()
                        incoming[child].append((parent, -2 - edge))
                    for edge, child in enumerate(node.children):
                        incoming[child].append((parent, edge))
                    if node.state is not None:
                        incoming[node.state].append((parent, -1))
                return Graph(self.nodes, self.top(), incoming, self.operations, len(self.memo))
            if op == 40:  # MARK: maintain positions without scanning the stack.
                if len(self.marks) >= MAX_MARKS:
                    fail('limit', 'Compiled data exceeds its nesting budget')
                self.marks.append(len(self.stack))
                if len(self.stack) >= MAX_STACK:
                    fail('limit', 'Compiled data stack exceeds its budget')
                self.stack.append(None)
                continue
            if op in (113, 114):  # BINPUT, LONG_BINPUT
                key = self.number('<B' if op == 113 else '<I')
                if key >= MAX_MEMO or key in self.memo or len(self.memo) >= MAX_MEMO:
                    fail('pickle_memo', 'Compiled memo requires bounded unique IDs')
                self.memo[key] = self.top()
                continue
            if op in (104, 106):  # BINGET, LONG_BINGET
                key = self.number('<B' if op == 104 else '<I')
                if key not in self.memo:
                    fail('pickle_memo', 'Compiled memo references an undefined ID')
                self.push(self.memo[key])
                continue
            if op in (78, 136, 137):  # None, True, False
                index = self.add('none' if op == 78 else 'bool', None if op == 78 else op == 136, start=start)
            elif op in (74, 75, 77):
                index = self.add('int', self.number({74: '<i', 75: '<B', 77: '<H'}[op]), start=start)
            elif op == 73 and self.ascii_int:
                kind, value = self.integer_line()
                index = self.add(kind, value, start=start)
            elif op in (138, 139):  # LONG1, LONG4; finite bounded integer.
                count = self.number('<B' if op == 138 else '<i')
                if not 0 <= count <= 16:
                    fail('limit', 'Compiled integer exceeds 128 bits')
                index = self.add('int', int.from_bytes(self.take(count), 'little', signed=True), start=start)
            elif op == 71:  # BINFLOAT
                number = self.number('>d')
                if not math.isfinite(number):
                    fail('pickle_data', 'Compiled data has a nonfinite number')
                index = self.add('float', number, start=start)
            elif op in (88, 84, 85) or (modern and op == 140):  # BINUNICODE, BINSTRING, SHORT_BINSTRING
                count = self.number('<B' if op in (85, 140) else '<I')
                if count > MAX_LITERAL:
                    fail('limit', 'Compiled literal exceeds 1 MiB')
                value = self.take(count)
                if op in (88, 140):
                    try:
                        value = value.decode('utf-8', 'strict')
                    except UnicodeError:
                        fail('pickle_unicode', 'Compiled Unicode requires strict UTF-8')
                index = self.add('unicode' if op in (88, 140) else 'bytes', value, start=start)
            elif op == 99:  # GLOBAL is a name pair, never a resolved object.
                parts = self.line(), self.line()
                if any(not part or re.fullmatch(rb'[A-Za-z_][A-Za-z_0-9.]*', part) is None for part in parts):
                    fail('pickle_global', 'Compiled global requires two bounded symbolic identifiers')
                index = self.add('global', tuple(part.decode('ascii') for part in parts), start=start)
            elif op in (41, 93, 125):
                index = self.add({41: 'tuple', 93: 'list', 125: 'dict'}[op], start=start)
            elif op in (116, 108, 100):  # TUPLE, LIST, DICT
                values = self.group()
                if op == 100 and len(values) % 2:
                    fail('pickle_stack', 'Compiled dictionary requires key/value pairs')
                index = self.add({116: 'tuple', 108: 'list', 100: 'dict'}[op], children=values, start=start)
            elif op in (133, 134, 135):
                count = op - 132
                values = [self.pop() for _ in range(count)][::-1]
                index = self.add('tuple', children=values, start=start)
            elif op in (97, 101, 115, 117):  # APPEND(S), SETITEM(S)
                values = self.group() if op in (101, 117) else [self.pop() for _ in range(2 if op == 115 else 1)][::-1]
                container = self.top()
                kind = 'dict' if op in (115, 117) else 'list'
                target = self.nodes[container]
                if kind == 'dict' and len(values) % 2:
                    fail('pickle_stack', 'Compiled dictionary operation requires key/value pairs')
                if self.symbolic_items and target.kind in ('newobj', 'reduce'):
                    # Preserve opaque mutation events as data. Constructors are
                    # never resolved, invoked or assumed to implement a container.
                    # Even an empty event makes the entire target opaque.
                    if self.edges + len(values) > MAX_EDGES:
                        fail('limit', 'Compiled symbolic graph exceeds its edge budget')
                    target.items_applied = True
                    for child in values:
                        self.cancel.check()
                        target.items.append(child)
                    self.edges += len(values)
                else:
                    if target.kind != kind:
                        fail('pickle_stack', 'Compiled container operation has the wrong data shape')
                    self.extend(container, values)
                continue
            elif op in (129, 82):  # NEWOBJ / REDUCE recorded, never invoked.
                arguments, symbol = self.pop(), self.pop()
                if self.nodes[arguments].kind != 'tuple' or self.nodes[symbol].kind != 'global':
                    fail('pickle_object', 'Compiled construction requires symbolic global and tuple arguments')
                index = self.add('newobj' if op == 129 else 'reduce', children=(symbol, arguments), start=start)
            elif op == 98:  # BUILD recorded, never applies __setstate__.
                state, target = self.pop(), self.top()
                node = self.nodes[target]
                if node.kind not in ('newobj', 'reduce') or node.state is not None or self.edges >= MAX_EDGES:
                    fail('pickle_object', 'Compiled object requires one bounded symbolic state')
                node.state = state
                self.edges += 1
                continue
            elif op == 48:  # POP (a mark is handled explicitly).
                if not self.stack:
                    fail('pickle_stack', 'Compiled POP requires a value')
                if self.stack[-1] is None:
                    self.marks.pop()
                self.stack.pop()
                continue
            elif op == 49:
                self.group()
                continue
            elif op == 50:
                self.push(self.top())
                continue
            else:
                fail('pickle_opcode', 'Compiled instruction is outside the explicit protocol-2 grammar')
            self.push(index)
        fail('pickle_bounds', 'Compiled data has no terminating STOP')


def parse_graph(raw, cancellation=None, *, symbolic_items=False, ascii_int=False):
    if type(symbolic_items) is not bool:
        fail('config', 'Symbolic item recording requires an exact boolean')
    if type(ascii_int) is not bool:
        fail('config', 'ASCII INT recording requires an exact boolean')
    if type(raw) is not bytes or not 3 <= len(raw) <= MAX_PICKLE:
        fail('limit', 'Compiled data exceeds its bounded stream size')
    if raw[:2] != b'\x80\x02':
        fail('pickle_protocol', 'Compiled data requires explicit Python2 protocol 2')
    return _Reader(raw, cancellation if cancellation is not None else Cancellation(),
                   symbolic_items=symbolic_items, ascii_int=ascii_int).run()


def parse_framed(raw, cancellation):
    if type(raw) is not bytes or not 3 <= len(raw) <= MAX_PICKLE or raw[:2] != bytes((128, 5)):
        fail('pickle_protocol', 'Expected bounded protocol 5 data')
    frames = []
    graph = _Reader(raw, cancellation, symbolic_items=True).run(frames)
    return graph, frames
