"""Qualified Love, Money, Rock'n'Roll English translation rows.

Sources of format facts: https://docs.lmr.su/books/komandy-scenariia
SPDX-License-Identifier: GPL-3.0-only
"""
from collections import defaultdict
import csv
from dataclasses import dataclass
from io import StringIO
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import configuration, mapping
from .simple_textasset import decode, encode
from .snapshot import same

FORMAT = 'vn_unity_container:love-money-en'
VARIANT = 'love-money-native-en-csv-v1'
MAGIC = b'SN-LMRR-CSV-1\0'
OBJECT_LIMIT = 1024**2 + 4104
MAX_ROWS = 10000
SCENARIO_ROW = re.compile(
    r'^[ \t]*(text[0-9]+):[ \t]+(?:([A-Za-z_][A-Za-z_0-9]{0,31})[ \t]+)?(?=")', re.M,
)
KEY = re.compile(r'text[0-9]{1,7}')
CONTROLS = re.compile(r'<[^<>\r\n]*>|\$[A-Za-z_][A-Za-z_0-9]*|\\.|[<>\[\]{}\r\n\t]')
ESCAPE = re.compile(r'\\.')


def fail(code, message):
    raise FormatError(code, message)


def project(localization, scenario):
    return MAGIC + pack('<I', len(localization)) + localization + scenario


def unpack(raw):
    start = len(MAGIC) + 4
    if (type(raw) is not bytes or not start < len(raw) <= start + 2 * OBJECT_LIMIT
            or not raw.startswith(MAGIC)):
        fail('variant', 'Expected linked native Love, Money, Rock’n’Roll localization')
    size, = unpack_from('<I', raw, len(MAGIC))
    if not 8 <= size <= OBJECT_LIMIT or not 8 <= len(raw) - start - size <= OBJECT_LIMIT:
        fail('bounds', 'Linked native TextAsset sizes are invalid')
    return raw[start:start + size], raw[start + size:]


def plain(value):
    return (bool(value.strip()) and '\0' not in value
            and not any(c in ESCAPE.sub('', value) for c in '\"\\\r\n'))


def valid_edit(old, new):
    return new == old or (plain(new) and CONTROLS.findall(old) == CONTROLS.findall(new))


@dataclass(frozen=True)
class Span:
    start: int
    end: int


def parse(raw):
    localized, scenario = unpack(raw)
    native, script = decode(localized), decode(scenario)
    if native.prefix != script.prefix or not script.text.startswith('label '):
        fail('variant', 'Native localization and scenario identities differ')
    roles = defaultdict(set)
    for match in SCENARIO_ROW.finditer(script.text):
        roles[match[1]].add(match[2])
    units, spans, seen = [], [], set()
    offsets = [0, *(match.end() for match in re.finditer(r'\r\n|\r|\n', native.text))]
    if offsets[-1] != len(native.text):
        offsets.append(len(native.text))
    reader = csv.reader(StringIO(native.text, newline=''), delimiter=';', strict=True)
    previous = 0
    try:
        for row in reader:
            start, end = offsets[previous], offsets[reader.line_num]
            previous = reader.line_num
            if not row:
                continue
            key, cell = row
            if key in seen or len(seen) >= MAX_ROWS:
                fail('metadata', 'Native translation table contains duplicate or excess keys')
            seen.add(key)
            if not KEY.fullmatch(key) or not (len(cell) >= 2 and cell[0] == cell[-1] == '"'):
                continue
            value = cell[1:-1]
            if not plain(value):
                continue
            record = native.text[start:end].rstrip('\r\n')
            possible = roles.get(key, ())
            speaker = next(iter(possible)) if len(possible) == 1 else None
            spans.append(Span(start + record.index(';') + 1, start + len(record)))
            units.append(Unit(key, value, speaker=speaker, order=len(units)))
    except FormatError:
        raise
    except (ValueError, csv.Error) as error:
        raise FormatError('metadata', 'Invalid native semicolon-delimited translation row') from error
    return Document(FORMAT, raw, tuple(units), (native, scenario, tuple(spans)))


def render_native(document, changes):
    native, scenario, spans = document.state
    known = {unit.key: unit.source for unit in document.units}
    if any(key not in known or not valid_edit(known[key], target) for key, target in changes.items()):
        fail('literal', 'Keep native tags, escaped quotes and control sequences in translation edits')
    parts, cursor = [], 0
    for unit, span in zip(document.units, spans, strict=True):
        target = changes.get(unit.key, unit.source)
        if target == unit.source:
            continue
        if len(target) > 65536:
            fail('limit', 'Edited native translation line exceeds its byte budget')
        csv_cell = '"' + ('"' + target + '"').replace('"', '""') + '"'
        parts.extend((native.text[cursor:span.start], csv_cell))
        cursor = span.end
    if not parts:
        return native.raw
    return encode(native, ''.join((*parts, native.text[cursor:])))


def validate_replacement(original, replacement, scenario):
    baseline = parse(project(original, scenario))
    fresh = parse(project(replacement, scenario))
    if [(u.key, u.speaker) for u in baseline.units] != [(u.key, u.speaker) for u in fresh.units]:
        fail('metadata', 'Native translation keys or narrator references changed')
    changes = {new.key: new.source for old, new in zip(baseline.units, fresh.units, strict=True)
               if old.source != new.source}
    if render_native(baseline, changes) != replacement:
        fail('metadata', 'Native translation changed opaque bytes outside the selected text cells')


class LoveMoneyEnglish:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid Love, Money, Rock’n’Roll translation configuration') from error
        if dict(value) != {'variant': VARIANT}:
            fail('config', 'Select the exact English native translation variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid native translation replacement mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original native localization document')
        baseline = parse(document.raw)
        if not same(document, baseline):
            fail('snapshot', 'Native localization snapshot changed')
        scenario = baseline.state[1]
        replacement = render_native(baseline, changes)
        output = project(replacement, scenario)
        fresh = parse(output)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units
        ]:
            fail('metadata', 'Native localization failed fresh text and narrator verification')
        return output
