# SPDX-License-Identifier: GPL-3.0-only
"""Bilingual MGScript menu tables with native JSON span preservation."""
from collections.abc import Mapping
from hashlib import sha256
import json

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans
from .compiled import CONTROLS


FIELDS = {
    'tips': ('Title',),
    'fragments': ('Title', 'Description'),
    'music': ('Name', 'ShortName', 'Details1Heading', 'Details1', 'Details2Heading', 'Details2'),
}


class MGScriptInterface:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_mgscript:interface'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'table', 'language'}
                or config['table'] not in FIELDS or config['language'] not in ('en', 'ja')):
            raise FormatError('config', 'Choose a supported native table and source language')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > 2**20:
            raise FormatError('limit', 'Expected a bounded native MGScript interface table')
        try:
            bom = raw[:3] if raw.startswith(b'\xef\xbb\xbf') else b''
            text = raw[len(bom):].decode('utf-8')
        except UnicodeError as exc:
            raise FormatError('encoding', 'Native MGScript interface tables use UTF-8') from exc
        root = parse_json_spans(text)
        table, language = config['table'], config['language']
        if root.kind != 'array' or not 1 <= len(root.value) <= 2048:
            raise FormatError('shape', 'Expected a bounded nonempty array of native interface rows')
        units, spans, seen = [], [], set()
        for row in root.value:
            identity = json_field(row, 'Id')
            if (identity is None or identity.kind != 'number' or len(identity.value) > 8
                    or not identity.value.isdecimal() or identity.value in seen):
                raise FormatError('metadata', 'Expected unique nonnegative native interface IDs')
            seen.add(identity.value)
            for field in FIELDS[table]:
                if table == 'music':
                    pair = json_field(row, field)
                    if pair is None and field != 'Name':
                        continue
                    if pair is None or pair.kind != 'object' or set(pair.value) != {'En', 'Jp'}:
                        raise FormatError('shape', 'Music room fields require the exact two-language object')
                    left, right = pair.value['En'], pair.value['Jp']
                else:
                    left, right = json_field(row, field), json_field(row, field+'Jp')
                if any(json_literal(node) is None for node in (left, right)):
                    raise FormatError('shape', 'Expected two native interface strings')
                selected = left if language == 'en' else right
                if not selected.value.strip():
                    continue
                units.append(Unit(f'{identity.value}/{field}', selected.value, order=len(units)))
                spans.append((selected.start, selected.end))
        state = (sha256(raw).hexdigest(), table, language, bom, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected the original MGScript interface document')
        baseline = self.parse(document.raw, config)
        if document != baseline or document.state != baseline.state:
            raise FormatError('snapshot', 'The native interface document changed')
        changes = dict(translations)
        originals = {unit.key: unit.source for unit in baseline.units}
        if any(key not in originals or type(value) is not str or not value.strip() or len(value) > 16000
               or CONTROLS.findall(value) != CONTROLS.findall(originals[key]) for key, value in changes.items()):
            raise FormatError('literal', 'Interface edits must preserve text controls and native field keys')
        _, _, _, bom, spans = baseline.state
        edits = sorted((start, end, changes[unit.key]) for unit, (start, end) in zip(baseline.units, spans, strict=True)
                       if unit.key in changes and unit.source != changes[unit.key])
        if not edits:
            return baseline.raw
        text = baseline.raw[len(bom):].decode('utf-8')
        out, cursor = [], 0
        for start, end, value in edits:
            out.extend((text[cursor:start], json.dumps(value, ensure_ascii=False)))
            cursor = end
        out.append(text[cursor:])
        try:
            result = bom + ''.join(out).encode('utf-8')
        except UnicodeError as exc:
            raise FormatError('encoding', 'Native interface edits require valid UTF-8') from exc
        fresh = self.parse(result, config)
        if [(u.key, u.source) for u in fresh.units] != [(u.key, changes.get(u.key, u.source)) for u in baseline.units]:
            raise FormatError('metadata', 'Native interface values or identities changed unexpectedly')
        return result
