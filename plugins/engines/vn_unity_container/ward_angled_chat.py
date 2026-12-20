# SPDX-License-Identifier: GPL-3.0-only
"""Two bilingual Ward chat rows with literal labels and protected delimiters."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json
import re

from scriptneko.sdk import FormatError, GameAssetError
from .ward_face_name_labels import WardResourcesWithFaceLabels
from .grasshopper_message import (
    CONTROLS, Document, FIELDS, GrasshopperMessageTable, VARIANT,
    WardEnclosedSenderLines, decode_projection, encode, fail, message_rows,
)

BASE = WardEnclosedSenderLines()
PLAIN = GrasshopperMessageTable()
TABLE = {'variant': VARIANT, 'table': 'MessageDic'}
SINGLE = 'P05_EV14_011'
THREAD = 'P05_EV16_009'
COUNTS = {SINGLE: 1, THREAD: 15}
ANGLE = re.compile(r'\\[45][<＜](?P<label>[\w/／]{1,24})[:：] ?(?P<body>[^<>＜＞]+)[>＞](?:\\0)?\\k')
PLAIN_LINE = re.compile(r'(?P<label>[/／])：(?P<body>[^<>＜＞]+)\\k')


def spans(key, source):
    """Return only the interior text. Wrappers and following commands stay native."""
    cursor = 0
    result = []
    for pos in range(COUNTS[key]):
        if pos:
            if source[cursor:cursor + 2] != r'\n':
                fail('identity', 'Missing native chat separator', key)
            cursor += 2
        expression = ANGLE if key == THREAD else PLAIN_LINE
        match = expression.match(source, cursor)
        if not match or not CONTROLS.sub('', match['body']).strip():
            fail('identity', 'Invalid chat label, delimiters or content', key)
        result.append((*match.span('body'), match['label']))
        cursor = match.end()
    if cursor != len(source):
        fail('identity', 'Unexpected text outside chat lines', key)
    return tuple(result)


def witness(source, parts):
    """Pin all noneditable syntax and in-body control order without storing messages."""
    fields = []
    cursor = 0
    for start, end, _ in parts:
        fields.append((source[cursor:start], CONTROLS.findall(source[start:end])))
        cursor = end
    fields.append(source[cursor:])
    return sha256(json.dumps(fields, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


class WardAngledChat:
    format_id = 'vn_unity_container:ward-angled-chat'
    api_version = 1
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'base', 'syntax'}:
            fail('config', 'Select a pinned Ward chat layout')
        BASE.validate_config(config['base'])
        syntax = config['syntax']
        if not isinstance(syntax, Mapping) or set(syntax) != set(COUNTS):
            fail('config', 'Both Ward chat layouts are required')
        for branch in syntax.values():
            if (not isinstance(branch, Mapping) or set(branch) != set(FIELDS)
                    or any(type(v) is not str or not re.fullmatch('[a-f0-9]{64}', v) for v in branch.values())):
                fail('config', 'Invalid bilingual chat witness')

    def _project(self, raw, config):
        self.validate_config(config)
        base = BASE.parse(raw, config['base'])
        native, selected, _ = decode_projection(raw)
        rows = message_rows(native.text, 'MessageDic')
        units, plan = [], {}
        for unit in base.units:
            key = unit.key.removeprefix('message-')
            if key not in COUNTS:
                units.append(replace(unit, order=len(units)))
                continue
            row = json.loads(rows[key][0][1])
            if unit.speaker or row['chrName'] != '':
                fail('identity', 'Cannot replace an explicit actor', key)
            for locale, field in FIELDS.items():
                source = row[field]
                parts = spans(key, source)
                if witness(source, parts) != config['syntax'][key][locale]:
                    fail('identity', 'Changed chat labels or controls', key)
                if field != selected:
                    continue
                names = []
                for number, (a, b, label) in enumerate(parts, 1):
                    name = f'{unit.key}.chat.{number:02d}'
                    units.append(replace(unit, key=name, source=source[a:b], speaker=label, order=len(units)))
                    names.append(name)
                plan[unit.key] = (source, parts, names)
        if len(plan) != len(COUNTS) or len({u.key for u in units}) != len(units):
            fail('identity', 'Missing or ambiguous Ward chat rows')
        return base, plan, Document(self.format_id, raw, tuple(units), None)

    def parse(self, raw, config):
        return self._project(raw, config)[2]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            fail('contract', 'Expected a Ward chat document')
        base, plan, original = self._project(document.raw, config)
        if document.units != original.units:
            fail('conflict', 'Chat snapshot changed')
        edits = dict(translations)
        if not edits.keys() <= {u.key for u in original.units}:
            fail('key', 'Unknown Ward chat unit')
        pending = {}
        for key, (source, parts, names) in plan.items():
            chunks, cursor = [], 0
            for (a, b, _), name in zip(parts, names, strict=True):
                value = edits.pop(name, source[a:b])
                if (type(value) is not str or len(value) > 40000 or not CONTROLS.sub('', value).strip()
                        or any(c in '<>＜＞' or ord(c) < 32 for c in value)
                        or CONTROLS.findall(value) != CONTROLS.findall(source[a:b])):
                    fail('controls', 'Preserve chat syntax and embedded commands', name)
                chunks.extend((source[cursor:a], value))
                cursor = b
            edited = ''.join(chunks) + source[cursor:]
            if len(edited) > 40000:
                fail('limit', 'Chat row exceeds its native text limit', key)
            if edited != source:
                pending[key] = edited

        output = BASE.render(base, edits, config['base']) if edits else document.raw
        if pending:
            # Base treats <...> as a single opaque control. For these two exact
            # witnesses, replace only the selected locale in the original JSON.
            fields = PLAIN.parse(output, TABLE)
            native, _, envelope = decode_projection(output)
            changes = []
            for unit, span in zip(fields.units, fields.state, strict=True):
                if unit.key in pending:
                    if plan[unit.key][0] != unit.source:
                        fail('conflict', 'Unexpected intervening chat edit', unit.key)
                    value = json.dumps(pending[unit.key], ensure_ascii=False)
                    changes.extend((a, b, value) for a, b in span.occurrences)
            text = native.text
            for a, b, value in sorted(changes, reverse=True):
                text = text[:a] + value + text[b:]
            output = envelope + encode(native, text)
        if self.parse(output, config).units != tuple(
                replace(u, source=translations.get(u.key, u.source)) for u in original.units):
            fail('conflict', 'Chat edit changed the source markers')
        return output


# Limit the extended validator to the selected native table. Other Ward
# packages retain their original requirement to preserve full <...> controls.
TABLE_PIN = 'd0dfbfad57a99cbdd22efdd226fe999646cfa2610489c69153e9c0803645a166'


def restore_chat_fields(original, changed, envelope):
    """Check the delimited edits, then undo only those edits for the base validator."""
    before = PLAIN.parse(envelope + original, TABLE)
    after = PLAIN.parse(envelope + changed, TABLE)
    first, _, _ = decode_projection(before.raw)
    second, _, _ = decode_projection(after.raw)
    if (first.prefix, first.bom) != (second.prefix, second.bom):
        fail('metadata', 'Changed original chat table identity')
    old = {u.key: (u, span) for u, span in zip(before.units, before.state, strict=True)}
    new = {u.key: (u, span) for u, span in zip(after.units, after.state, strict=True)}
    edits = []
    for key in COUNTS:
        name = 'message-' + key
        if name not in old or name not in new:
            fail('identity', 'Missing native chat row', key)
        a, origins = old[name]
        b, targets = new[name]
        if (a.speaker or b.speaker or len(origins.occurrences) != len(targets.occurrences)
                or witness(a.source, spans(key, a.source)) != witness(b.source, spans(key, b.source))):
            fail('identity', 'Changed native chat labels or controls', key)
        if a.source != b.source:
            for (p, q), (x, y) in zip(origins.occurrences, targets.occurrences, strict=True):
                if second.text[x:y] != json.dumps(b.source, ensure_ascii=False):
                    fail('metadata', 'Noncanonical chat replacement', key)
                edits.append((x, y, first.text[p:q]))
    if not edits:
        return changed
    text = second.text
    for start, end, raw in sorted(edits, reverse=True):
        text = text[:start] + raw + text[end:]
    if encode(second, second.text) != changed:
        fail('metadata', 'Changed native chat padding')
    return encode(second, text)


class WardAngledResources(WardResourcesWithFaceLabels):
    codec_id = 'vn_unity_container:ward-resources-angled-chat'

    def validate_text_replacement(self, entry, original, raw):
        if raw != original and sha256(entry.prefix).hexdigest() == TABLE_PIN:
            try:
                raw = restore_chat_fields(original, raw, entry.envelope)
            except FormatError as error:
                raise GameAssetError('variant', 'Invalid Ward chat edit') from error
        super().validate_text_replacement(entry, original, raw)
