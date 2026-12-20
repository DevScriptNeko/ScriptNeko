# SPDX-License-Identifier: GPL-3.0-only
"""Exact UTF-16LE Hatoful runtime localization table."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from .hatoful_dialogue import HatofulMarkedText, speaker
from .freeze import mapping as capture_mapping
from .snapshot import same
from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_unity_container:hatoful-localisation-unicode'
VARIANT = 'hatoful-runtime-localisation-table-v1'
REVIEWED_SCENES = 'hatoful-runtime-localisation-reviewed-scene-controls-v1'
REVIEWED_PERCENTAGES = {
    'otome:0806:0806-7:$namef:5': '0.05%',
    'otome:0806:0806-7:$namef:10': '99.95%',
}
REVIEWED_JA_UID = 'otome:0707:NARATOR:25'
REVIEWED_JA_STOCK_SHA256 = 'b3ae360ecfb8f2e67d90a24817ad3aaf48aa8acbbf67b9e7b451b5fc50262e44'
COLUMNS = {'en': 1, 'ja': 2, 'it': 3, 'de': 4, 'fr': 5, 'es': 6, 'ru': 7}
HEADER = 'UID\tEN\tJP\tIT\tGER\tFR\tSP\tRussian'
BOM = b'\xff\xfe'
KEY = re.compile(r'\{[^{}\r\n\t]{1,512}\}')
MAX_FILE = 24 * 1024**2
MAX_ROWS = 15000
MAX_VALUE = 65536


@dataclass(frozen=True)
class Cell:
    index: int
    wrapper: str
    controls: tuple[str, ...]


def fail(code, detail):
    raise FormatError(code, detail)


def native_cell(native):
    if len(native) > 3 and native.startswith('"') and native.endswith('"'):
        return (native[1:-1].replace('""', '"'), 'escaped') if native.startswith('"""') else (native[1:-1], 'wrapped')
    return native, ''


def encode_cell(value, wrapper):
    if wrapper == 'escaped':
        candidate = '"' + value.replace('"', '""') + '"'
        if native_cell(candidate)[0] == value:
            return candidate
    if not wrapper and native_cell(value)[0] == value:
        return value
    if value.startswith('"'):
        candidate = '"' + value.replace('"', '""') + '"'
    else:
        candidate = '"' + value + '"'
    if native_cell(candidate)[0] == value:
        return candidate
    if native_cell(value)[0] == value:
        return value
    fail('literal', 'Hatoful cannot represent this text with its native quoting rules')



def scene_text(value, key, config):
    if (config['variant'] == REVIEWED_SCENES and config['locale'] == 'ja'
            and key == REVIEWED_JA_UID and sha256(value.encode('utf-8')).hexdigest() == REVIEWED_JA_STOCK_SHA256):
        # This source cell contains [r[ in the position of the ordinary [r] break.
        return value.replace('[r[', '[r]', 1)
    return value


def scene_controls(text, key, config):
    percentage = (REVIEWED_PERCENTAGES.get(key)
                  if config['variant'] == REVIEWED_SCENES and config['locale'] == 'en' else None)
    if percentage is None:
        return HatofulMarkedText._controls(text)
    expression = r'(?<![\w.])' + re.escape(percentage) + r'(?=$|\s|[.,!?;\[])'
    matches = tuple(re.finditer(expression, text))
    if len(matches) != 1:
        fail('controls', 'Keep the original standalone decimal percentage')
    match, = matches
    before = HatofulMarkedText._controls(text[:match.start()])
    after = HatofulMarkedText._controls(text[match.end():])
    return (*before, percentage, *after)


class HatofulLocalisation:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'locale'}
                or config['variant'] not in (VARIANT, REVIEWED_SCENES) or config['locale'] not in COLUMNS):
            fail('config', 'Select one of the seven installed Hatoful language columns')

    @staticmethod
    def table(raw):
        if type(raw) is not bytes or not 10 < len(raw) <= MAX_FILE or not raw.startswith(BOM):
            fail('variant', 'Expected the bounded Little Endian Hatoful Unicode table')
        try:
            text = raw[len(BOM):].decode('utf-16-le', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid UTF-16LE table') from error
        if '\r' in text or '\0' in text or not text.endswith('\n'):
            fail('variant', 'Preserve LF and native table framing')
        rows = text.split('\n')
        if rows[0] != HEADER or len(rows) > MAX_ROWS:
            fail('variant', 'Unexpected Hatoful localization columns or row count')
        return rows

    def parse(self, raw, config):
        self.validate_config(config)
        selected = COLUMNS[config['locale']]
        units, spans, seen = [], [], set()
        for number, logical in enumerate(self.table(raw)[1:-1], 1):
            row = logical.split('\t')
            if len(row) != len(COLUMNS) + 1 or any(len(cell) > MAX_VALUE for cell in row):
                fail('structure', 'Invalid native table row')
            if not row[0] and all('{' not in cell and '}' not in cell for cell in row[1:]):
                continue
            uid = row[0]
            if not KEY.fullmatch(uid) or uid in seen or any('{' in cell or '}' in cell for cell in row[1:]):
                fail('structure', 'Invalid or ambiguous native lookup row')
            seen.add(uid)
            value, wrapper = native_cell(row[selected])
            key = uid[1:-1]
            value = scene_text(value, key, config)
            if not value.strip():
                continue
            try:
                tokens = scene_controls(value, key, config)
            except FormatError as error:
                if error.diagnostic.code != 'controls':
                    raise
                continue
            units.append(Unit(key, value, speaker=speaker(uid), order=len(units)))
            spans.append(Cell(number, wrapper, tokens))
        return Document(FORMAT, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected a Hatoful table and a target mapping')
        original = self.parse(document.raw, config)
        if not same(original, document):
            fail('snapshot', 'Native Hatoful table metadata changed')
        try:
            edits = capture_mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Hatoful target mapping cannot be captured') from error
        if not same(original, document):
            fail('snapshot', 'Native Hatoful table metadata changed during target capture')
        fields = {unit.key: (unit, cell) for unit, cell in zip(original.units, original.state, strict=True)}
        if not edits.keys() <= fields.keys() or any(type(key) is not str or type(value) is not str for key, value in edits.items()):
            fail('key', 'Unknown native Hatoful UID')
        rows = self.table(original.raw)
        selected = COLUMNS[config['locale']]
        changed = False
        for key, target in edits.items():
            unit, cell = fields[key]
            if target == unit.source:
                continue
            if (type(target) is not str or not target.strip() or len(target) > MAX_VALUE
                    or any(ord(c) < 32 or c in '{}\ufeff\x85\u2028\u2029' for c in target)
                    or scene_controls(target, key, config) != cell.controls):
                fail('controls', 'Keep the original controls and nonempty single-line content')
            row = rows[cell.index].split('\t')
            row[selected] = encode_cell(target, cell.wrapper)
            rows[cell.index] = '\t'.join(row)
            changed = True
        if not changed:
            return original.raw
        try:
            output = BOM + '\n'.join(rows).encode('utf-16-le', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Target text contains invalid Unicode') from error
        fresh = self.parse(output, config)
        expected = [(u.key, edits.get(u.key, u.source), u.speaker) for u in original.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('projection', 'Native Hatoful table edit changed its stable projection')
        return output
