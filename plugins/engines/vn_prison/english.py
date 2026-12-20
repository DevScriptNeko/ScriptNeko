# SPDX-License-Identifier: GPL-3.0-only
"""Paired, literal-only translations in Steam Prison English RPC2 records.

All references are inert index numbers in the symbolic graph. No interpreter
or game module is involved. Keep source-style statements and their parsed
literal fields together, preserving controls, roles and option identifiers.
"""
from collections.abc import Mapping
from hashlib import sha256
import re
import struct
import zlib

from plugins.vn_renpy_container import compiled as wire
from scriptneko.sdk import Cancellation, Document, FormatError, Unit

ID = 'vn_prison:english'
CFG = {'variant': 'steam-prison-english-753-v1'}
FRAME = 'rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3'


def check(ok, reason='Unexpected English statement layout'):
    if not ok:
        raise FormatError('prison_layout', reason)


def quote(value, select):
    check(type(value) is str and len(value) <= wire.MAX_LITERAL, 'Invalid text length')
    check(not any(c in value for c in ('\\', '\r', '\t', '\x00')), 'Unexpected escape in literal')
    check(not select or ('"' not in value and '\n' not in value), 'Keep choices on one line without double quotes')
    body = value.replace("'", "\\'") if select else value.replace('"', '\\"').replace('\n', '\\n')
    return '"' + body + '"'


def literal(expr, select):
    check(type(expr) is str and len(expr) >= 2 and expr[0] == expr[-1] == '"')
    body = expr[1:-1]
    value = body.replace("\\'", "'") if select else body.replace('\\"', '"').replace('\\n', '\n')
    check(quote(value, select) == expr, 'Noncanonical expression or escape')
    return value


def compose(command, values):
    if command == 'select':
        return 'select ' + ' '.join(str(i) + ':' + v for i, v in enumerate(values))
    return 's ' + command + values[0]


def fields(frame, cancellation):
    g = wire.parse_graph(frame.payload, cancellation, symbolic_items=True)
    wire._metadata(g)
    nodes = g.nodes
    def children(ref, kind, n=None, exclusive=True):
        node = nodes[ref]
        check(node.kind == kind and not node.items_applied and (n is None or len(node.children) == n))
        check(not exclusive or len(g.incoming[ref]) == 1, 'Shared statement path')
        return node.children

    def symbol(ref, kind):
        check(nodes[ref].kind == 'global' and nodes[ref].value == kind)

    def state(ref):
        info = wire._attributes(g, ref, {})
        check(info is not None and info[2], 'Shared statement state')
        return {k: v[0] for k, v in info[1].items()}

    def atom(ref, kind='unicode'):
        node = nodes[ref]
        check(node.kind == kind)
        return node.value

    def span(ref):
        node = nodes[ref]
        check(node.kind == 'unicode' and len(g.incoming[ref]) == 1 and
              frame.payload[node.start:node.start+1] == b'X', 'Expected exclusive Unicode field')
        return node.start, node.stop

    statements = set()
    for i, node in enumerate(nodes):
        if node.kind == 'newobj' and nodes[node.children[0]].value == ('renpy.ast', 'Translate'):
            attrs = state(i)
            check(atom(attrs['language']) == 'english', 'Expected the English translation')
            stmt, = children(attrs['block'], 'list', 1)
            check(stmt not in statements and nodes[stmt].kind == 'newobj')
            symbol(nodes[stmt].children[0], ('renpy.ast', 'UserStatement'))
            statements.add(stmt)

    units = []
    records = []
    for pos, node in enumerate(nodes):
        if node.kind != 'newobj' or nodes[node.children[0]].value != ('renpy.ast', 'UserStatement'):
            continue
        cancellation.check()
        check(pos in statements)
        statements.remove(pos)
        a = state(pos)
        check(nodes[a['code_block']].kind == 'none' and
              not children(a['block'], 'list') and not children(a['subparses'], 'list'))
        head, data = children(a['parsed'], 'tuple', 2)
        op, = children(head, 'tuple', 1, exclusive=False)
        left, right = children(data, 'tuple', 2)
        label = None
        select = atom(op) == 'select'
        refs = []
        if select:
            command = 'select'
            ordered, args = children(right, 'reduce', 2)
            symbol(ordered, ('collections', 'OrderedDict'))
            table, = children(args, 'tuple', 1)
            rows = children(table, 'list')
            check(len(rows) in (2, 3))
            for j, r in enumerate(rows):
                key, value = children(r, 'list', 2)
                check(atom(key) == str(j))
                refs.append(value)
        else:
            check(atom(op) == 's')
            command = '' if nodes[left].kind == 'none' else atom(left)
            if command:
                check(2 <= len(command) <= 256 and command.endswith('：') and command.isprintable())
                label = command[:-1]
            expr, args = children(right, 'newobj', 2)
            symbol(expr, ('renpy.ast', 'PyExpr'))
            val, filename, line_no, dialect = children(args, 'tuple', 4)
            check(atom(dialect, 'int') == 3)
            refs.append(val)
        representations = [atom(ref) for ref in refs]
        check(atom(a['line']) == compose(command, representations), 'Conflicting literal copies')
        row = []
        for j, ref in enumerate(refs):
            value = literal(representations[j], select)
            if not value:
                check(not select and label is None)
                continue
            controls = wire._controls(value)
            check(controls is not None and controls[1], 'Unsupported text controls')
            check(len(units) < wire.MAX_UNITS)
            idx = len(units)
            key = ('choice' if select else 'say') + '-%06d-%d' % (pos, j)
            units.append(Unit(key, value, speaker=label, order=idx))
            row.append((idx, span(ref), controls[0]))
        if row:
            records.append((span(a['line']), command, tuple(row)))
    check(not statements, 'Missing statement')
    return tuple(units), tuple(records)


def rewrite(frame, replacements):
    size = len(frame.payload)
    cursor = 0
    pieces = []
    for (start, stop), value in sorted(replacements.items()):
        check(cursor <= start < stop <= len(frame.payload))
        encoded = value.encode('utf-8')
        size += len(encoded) + 5 - (stop - start)
        check(len(encoded) <= wire.MAX_LITERAL and size <= wire.MAX_PICKLE, 'Literal budget exceeded')
        pieces.extend((frame.payload[cursor:start], b'X' + struct.pack('<I', len(encoded)) + encoded))
        cursor = stop
    pieces.append(frame.payload[cursor:])
    compressed = zlib.compress(b''.join(pieces), 6)
    size1 = len(frame.inactive)
    header = b'RENPY RPC2' + struct.pack('<6I', 1, 46, size1, 2, 46 + size1, len(compressed)) + bytes(12)
    return header + frame.inactive + compressed + frame.trailer


class English:
    format_id = ID
    api_version = 1
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        check(isinstance(config, Mapping) and dict(config) == CFG, 'Select Steam Prison English')

    def parse(self, raw, config):
        self.validate_config(config)
        frame = wire._frame(raw, FRAME)
        try:
            units, records = fields(frame, self.cancellation)
        except (IndexError, KeyError, TypeError, UnicodeError) as exc:
            raise FormatError('prison_layout', 'Invalid structure in translation block') from exc
        return Document(ID, raw, units, (sha256(raw).digest(), records))

    def render(self, document, translations, config):
        check(type(document) is Document and isinstance(translations, Mapping))
        base = self.parse(document.raw, config)
        check(base == document, 'Unexpected source snapshot')
        changes = dict(translations)
        check(set(changes) <= {u.key for u in base.units}, 'Unknown translation key')
        patches = {}
        expected = []
        for statement, command, row in base.state[1]:
            values = []
            dirty = False
            for index, field, tokens in row:
                u = base.units[index]
                value = changes.get(u.key, u.source)
                quoted = quote(value, command == 'select')
                check(wire._controls(value) == (tokens, True), 'Keep placeholders and controls intact')
                expected.append((u.key, value, u.speaker))
                values.append(quoted)
                if value != u.source:
                    dirty = True
                    patches[field] = quoted
            if dirty:
                patches[statement] = compose(command, values)
        if not patches:
            return base.raw
        output = rewrite(wire._frame(base.raw, FRAME), patches)
        actual = self.parse(output, config)
        check([(u.key, u.source, u.speaker) for u in actual.units] == expected, 'Field or speaker mismatch')
        return output
