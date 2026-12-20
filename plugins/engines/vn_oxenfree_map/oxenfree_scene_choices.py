"""Exact authored fallback labels of the OXENFREE dialogue choice UI.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from json import dumps
import re
from struct import unpack_from

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans

from .death_mark_ii import packed, string
from .freeze import configuration, mapping
from .oxenfree_dialogue import CONTROLS
from .snapshot import same


FORMAT = 'vn_unity_container:oxenfree-scene-choice-literals'
CONFIG = {'variant': 'oxenfree-unity6-scene-choice-literals-v1'}
ARGUMENTS = ('left', 'right', 'top')
MAX_OBJECT = 3 * 1024**2
MAX_NODE = 524288
MAX_NODES = 8192
MAX_LITERAL = 2048
KEY = re.compile(r'[0-9]{1,12}\Z')


@dataclass(frozen=True)
class Literal:
    key: str
    start: int
    end: int


@dataclass(frozen=True)
class Node:
    start: int
    end: int
    text: str
    literals: tuple[Literal, ...]


def fail(code, message):
    raise FormatError(code, message)


def field(node, name):
    return json_literal(json_field(node, name))


def is_key(value):
    return bool(value and KEY.fullmatch(value))


def collect(raw):
    if (type(raw) is not bytes or not 40 <= len(raw) <= MAX_OBJECT
            or unpack_from('<iq', raw, 16) != (1, 826)):
        fail('variant', 'Expected an exact OXENFREE scene Script object')
    _, at = string(raw, 28, 256)
    if at + 4 > len(raw):
        fail('bounds', 'OXENFREE scene graph node count is truncated')
    count, = unpack_from('<I', raw, at)
    at += 4
    if not 1 <= count <= MAX_NODES:
        fail('limit', 'OXENFREE scene graph exceeds the admitted node count')
    units, state, identities = [], [], set()
    for _ in range(count):
        begin = at
        text, at = string(raw, at, MAX_NODE)
        if 'InitiateChoice' not in text:
            continue
        value = parse_json_spans(text)
        details = json_field(value, '_content')
        if field(details, 'command') != 'InitiateChoice':
            continue
        active = json_field(details, 'active')
        if not active or active.kind != 'boolean':
            fail('variant', 'OXENFREE choice graph is missing its active flag')
        if not active.value:
            continue
        identity = json_field(value, '_id')
        params = json_field(details, 'parameters')
        port_node = json_field(value, '_ports')
        if (not identity or identity.kind != 'number' or not is_key(identity.value)
                or not port_node or port_node.kind != 'array' or identity.value in identities):
            fail('variant', 'OXENFREE choice graph has an unexpected native identity or ports')
        identities.add(identity.value)
        ports = {field(port, 'name'): json_field(port, 'connections') for port in port_node.value}
        literals = []
        for arg in ARGUMENTS:
            param = json_field(params, arg)
            element = json_field(param, 'value')
            port = ports.get('Param_' + arg)
            if (not element or element.kind != 'string' or field(param, 'paramType') != 'StringParameter'
                    or field(param, 'valueType') != 'System.String' or field(param, 'name') != arg
                    or not port or port.kind != 'array'):
                fail('variant', 'OXENFREE choice graph has an unexpected argument layout')
            source = element.value
            if not source.strip() or is_key(source) or port.value:
                continue
            if len(source.encode('utf8')) > MAX_LITERAL:
                fail('limit', 'OXENFREE choice literal exceeds its native text bound')
            key = f'{identity.value}:{arg}'
            units.append(Unit(key, source, order=len(units)))
            literals.append(Literal(key, element.start, element.end))
        if literals:
            state.append(Node(begin, at, text, tuple(sorted(literals, key=lambda x: x.start))))
    if not units:
        fail('variant', 'OXENFREE scene Script does not contain qualified choice literals')
    return Document(FORMAT, raw, tuple(units), tuple(state))


class OxenfreeSceneChoiceLiterals:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        try:
            match = dict(configuration(config)) == CONFIG
        except (TypeError, ValueError):
            match = False
        if not match:
            fail('config', 'Choose the exact OXENFREE scene choice literal variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return collect(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail('snapshot', 'Expected an original OXENFREE scene choice document')
        baseline = collect(document.raw)
        if not same(document, baseline):
            fail('snapshot', 'OXENFREE scene choice document does not match its original')
        try:
            edits = mapping(translations, len(baseline.units))
        except ValueError as error:
            raise FormatError('mapping', 'Invalid OXENFREE choice translation map') from error
        source = {unit.key: unit.source for unit in baseline.units}
        if set(edits) - set(source):
            fail('mapping', 'Unknown OXENFREE authored choice key')
        for key, new in edits.items():
            old = source[key]
            if old == new:
                continue
            try:
                size = len(new.encode('utf8')) if type(new) is str else 0
            except UnicodeError as error:
                raise FormatError('encoding', 'OXENFREE choice text must be UTF-8') from error
            if (not 1 <= size <= MAX_LITERAL or not new.strip() or is_key(new.strip()) or '\0' in new
                    or CONTROLS.findall(old) != CONTROLS.findall(new)
                    or old[:len(old)-len(old.lstrip())] != new[:len(new)-len(new.lstrip())]
                    or old[len(old.rstrip()):] != new[len(new.rstrip()):]):
                fail('literal', 'OXENFREE choice edits must retain whitespace and native controls and remain literal text')
        output, offset = [], 0
        for node in baseline.state:
            replacements = tuple(span for span in node.literals if span.key in edits and edits[span.key] != source[span.key])
            if not replacements:
                continue
            pieces, cursor = [], 0
            for span in replacements:
                pieces.extend((node.text[cursor:span.start], dumps(edits[span.key], ensure_ascii=False)))
                cursor = span.end
            revised = ''.join((*pieces, node.text[cursor:]))
            if len(revised.encode('utf8')) > MAX_NODE:
                fail('limit', 'Rebuilt OXENFREE choice graph node exceeds its bounds')
            output.extend((baseline.raw[offset:node.start], packed(revised)))
            offset = node.end
        if not output:
            return baseline.raw
        result = b''.join((*output, baseline.raw[offset:]))
        fresh = collect(result)
        if [(u.key, u.source) for u in fresh.units] != [(u.key, edits.get(u.key, u.source)) for u in baseline.units]:
            fail('metadata', 'Rebuilding OXENFREE choice literals changed native identities')
        return result
