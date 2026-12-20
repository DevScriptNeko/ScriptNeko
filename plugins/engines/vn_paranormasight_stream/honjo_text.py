"""Original Hazy line-map editing with immutable native speaker bindings.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections import defaultdict
from dataclasses import dataclass
import json
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from plugins.vn_unity_container.simple_textasset import decode, encode

FORMAT = 'vn_paranormasight_stream:honjo-text'
VARIANT = 'honjo-native-locale-v1'
MAGIC = b'SNHNJ001'
MAX_TEXT = 4 * 1024**2
MAX_NAMES = 1024**2
KEY = re.compile(r'[A-Za-z0-9_]{1,100}_[0-9]{4,5}\Z')
CONTROLS = re.compile(r'\[[^\[\]\r\n]*\]|[\[\]]|<[^<>\r\n]*>|\{[^{}\r\n]*\}|\\.|%[A-Za-z_][A-Za-z0-9_]*|[<>\x00-\x1f\x7f]')


@dataclass(frozen=True)
class State:
    native: object
    labels: tuple
    spans: tuple


def project(native, labels):
    body = json.dumps(sorted(labels.items()), ensure_ascii=False, separators=(',', ':')).encode('utf8')
    if len(body) > MAX_NAMES:
        raise FormatError('limit', 'Hazy native speaker bindings exceed their byte budget')
    return MAGIC + pack('<I', len(body)) + body + native


def split(raw):
    if type(raw) is not bytes or not 20 < len(raw) <= MAX_TEXT + MAX_NAMES + 8192 or raw[:8] != MAGIC:
        raise FormatError('variant', 'Expected an exact native Hazy text projection')
    size = unpack_from('<I', raw, 8)[0]
    if not 2 <= size <= MAX_NAMES or 12 + size >= len(raw):
        raise FormatError('bounds', 'Hazy speaker binding envelope is invalid')
    try:
        values = json.loads(raw[12:12 + size].decode('utf8'))
    except (ValueError, RecursionError) as error:
        raise FormatError('metadata', 'Hazy native speaker bindings are invalid') from error
    if type(values) is not list or len(values) > 30000:
        raise FormatError('limit', 'Hazy native speaker binding count exceeds its bounds')
    labels = {}
    for row in values:
        if (type(row) is not list or len(row) != 2 or type(row[0]) is not str or not KEY.fullmatch(row[0])
                or row[0] in labels or type(row[1]) is not str or not 0 < len(row[1]) <= 128
                or not row[1].isprintable()):
            raise FormatError('metadata', 'Invalid native Hazy speaker record')
        labels[row[0]] = row[1]
    return raw[12 + size:], labels


def parse(raw):
    native, labels = split(raw)
    text = decode(native, max_script=MAX_TEXT)
    rows = defaultdict(list)
    position = 0
    for line in re.split(r'(\r\n|\r|\n)', text.text):
        if line in ('\r', '\n', '\r\n'):
            position += len(line)
            continue
        key, comma, value = line.partition(',')
        if comma and KEY.fullmatch(key) and value.strip() and '\0' not in value:
            rows[key].append((position + len(key) + 1, position + len(line), value))
        position += len(line)
    if len(rows) > 30000:
        raise FormatError('limit', 'Hazy native locale has too many rows')
    units, spans = [], []
    for key, entries in rows.items():
        if len({value for _, _, value in entries}) != 1:
            continue
        units.append(Unit(key, entries[0][2], speaker=labels.get(key), order=len(units)))
        spans.extend((start, end, key) for start, end, _ in entries)
    if labels.keys() - {u.key for u in units}:
        raise FormatError('metadata', 'Hazy speaker map references an unqualified locale row')
    return Document(FORMAT, raw, tuple(units), State(text, tuple(sorted(labels.items())), tuple(sorted(spans))))


class HonjoText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the exact Hazy native localization variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected original native Hazy text')
        old = parse(document.raw)
        if old != document or old.state != document.state:
            raise FormatError('snapshot', 'Native Hazy text snapshot changed')
        changes = dict(replacements)
        known = {u.key: u.source for u in old.units}
        for key, value in changes.items():
            if (key not in known or type(value) is not str or not value.strip() or len(value) > 65535
                    or '\r' in value or '\n' in value or CONTROLS.findall(known[key]) != CONTROLS.findall(value)):
                raise FormatError('literal', 'Hazy locale edits must preserve native controls and physical lines')
        if not any(known[key] != value for key, value in changes.items()):
            return old.raw
        pieces, position = [], 0
        for start, end, key in old.state.spans:
            if key not in changes or changes[key] == known[key]:
                continue
            pieces.extend((old.state.native.text[position:start], changes[key]))
            position = end
        pieces.append(old.state.native.text[position:])
        native = encode(old.state.native, ''.join(pieces), max_script=MAX_TEXT)
        result = project(native, dict(old.state.labels))
        fresh = parse(result)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in old.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            raise FormatError('metadata', 'Hazy export changed a text identity or native speaker binding')
        return result
