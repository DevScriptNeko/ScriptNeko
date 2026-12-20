"""Stable per-call native dialogue editing with optional source speaker labels.

SPDX-License-Identifier: GPL-3.0-only
"""
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Mapping
import json

from scriptneko.sdk import Document, FormatError, Unit

from .native import (ALIAS, HEADER, LANGUAGES, MAX_BYTES, MAX_TABLE, U32,
                     encoded_string, fail, language_groups, literal, parse_native)

ID = 'vn_nscript_nsp:dialogue'
VARIANT = 'nscript-language-branches-v1'
ENVELOPE = b'SN-NSP\0'
MAX_METADATA = 64 * 1024


def display_names(native, locale):
    labels_by_offset = defaultdict(set)
    for alias, offset in native.labels:
        if ALIAS.fullmatch(alias):
            labels_by_offset[offset].add(alias)
    offsets = sorted(labels_by_offset)
    names = defaultdict(set)
    for branch, rows in language_groups(native, locale):
        position = bisect_right(offsets, branch.offset) - 1
        if position < 0 or len(labels_by_offset[offsets[position]]) != 1:
            continue
        for row in rows:
            if row.op == 0 and row.action == 'name' and len(row.arguments) == 1:
                arg, = row.arguments
                if arg.kind == 3:
                    name = native.strings[arg.value]
                    if 0 < len(name) <= 120 and name.isprintable() and literal(name):
                        names[next(iter(labels_by_offset[offsets[position]]))].add(name)
    return {alias: next(iter(found)) for alias, found in names.items() if len(found) == 1}


def envelope(names):
    payload = json.dumps(names, separators=(',', ':'), sort_keys=True).encode('ascii')
    if len(payload) > MAX_METADATA:
        fail('limit', 'NScript name metadata exceeds its byte budget')
    return ENVELOPE + U32.pack(len(payload)) + payload


def split(raw):
    if not raw.startswith(ENVELOPE):
        return b'', raw, {}
    start = len(ENVELOPE) + U32.size
    if len(raw) <= start:
        fail('bounds', 'Missing NScript name metadata')
    count, = U32.unpack_from(raw, len(ENVELOPE))
    end = start + count
    if not 2 <= count <= MAX_METADATA or end >= len(raw):
        fail('bounds', 'Invalid NScript name metadata size')
    try:
        names = json.loads(raw[start:end])
    except (UnicodeError, ValueError) as error:
        raise FormatError('variant', 'Invalid NScript name metadata') from error
    if (type(names) is not dict or any(not ALIAS.fullmatch(alias) or type(name) is not str
            or not 0 < len(name) <= 120 or not name.isprintable() for alias, name in names.items())):
        fail('variant', 'Invalid NScript source alias or name')
    return raw[:end], raw[end:], names


class NspDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'locale'}
                or config['variant'] != VARIANT or type(config['locale']) is not str
                or config['locale'] not in LANGUAGES):
            fail('config', 'Select an explicit NScript language slot')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES + MAX_METADATA + 16:
            fail('limit', 'NScript document exceeds its byte budget')
        _, data, names = split(raw)
        native = parse_native(data)
        units, references = [], []
        used = set()
        for _, group in language_groups(native, config['locale']):
            speaker = None
            if group and group[0].op == 0 and not group[0].arguments:
                speaker = names.get(group[0].action)
            for row in group:
                if row.op in (3, 4, 7, 8):
                    speaker = None
                if row.op != 1 or row.action != 1:
                    continue
                arg, = row.arguments
                if arg.kind != 3:
                    continue
                text = native.strings[arg.value]
                if arg.offset in used or not literal(text):
                    continue
                key = f'text-{arg.offset:07d}'
                units.append(Unit(key, text, speaker=speaker, order=len(units)))
                references.append((key, arg.offset))
                used.add(arg.offset)
        return Document(ID, raw, tuple(units), (len(native.code), len(native.strings),
                                                native.string_end, tuple(references)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected an inspected NScript document and translation mapping')
        before = self.parse(document.raw, config)
        if before != document:
            fail('snapshot', 'NScript document differs from its inspected projection')
        expected = {unit.key: unit.source for unit in before.units}
        changes = {}
        for key, target in translations.items():
            if type(key) is not str or key not in expected or not literal(target) or key in changes:
                fail('literal', 'Invalid or repeated NScript translation')
            if target != expected[key]:
                changes[key] = target
                expected[key] = target
        if not changes:
            return before.raw
        prefix, native, _ = split(before.raw)
        length, count, string_end, references = before.state
        header = bytearray(native[:HEADER.size])
        code_end = HEADER.size + length
        code = bytearray(native[HEADER.size:code_end])
        appended = {}
        for key, offset in references:
            if key in changes:
                target = changes[key]
                if target not in appended:
                    appended[target] = (count + len(appended), encoded_string(target))
                U32.pack_into(code, offset, appended[target][0])
        if count + len(appended) > MAX_TABLE:
            fail('limit', 'NScript translations exceed the native string table budget')
        U32.pack_into(header, 12, count + len(appended))
        strings = b''.join(data for _, data in appended.values())
        result = b''.join((prefix, header, code, native[code_end:string_end], strings, native[string_end:]))
        after = self.parse(result, config)
        if [(unit.key, unit.source, unit.speaker) for unit in after.units] != [
                (unit.key, expected[unit.key], unit.speaker) for unit in before.units]:
            fail('projection', 'NScript replacement altered text or speaker identities')
        return result
