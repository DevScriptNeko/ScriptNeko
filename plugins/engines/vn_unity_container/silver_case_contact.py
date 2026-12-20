# SPDX-License-Identifier: GPL-3.0-only
"""Edit shared Contact menu labels in The Silver Case."""
from collections.abc import Mapping
import json
import re

from .grasshopper_message import CONTROLS, decode_native, locale_envelope
from .textasset_v15 import encode
from scriptneko.sdk import Document, FormatError, Unit, json_literal, parse_json_spans
from .silver_case_quiz import Span

CONFIG = {'variant': 'silver-case-unity5-contact-labels-v1'}
FORMAT = 'vn_unity_container:silver-case-contact-json'
SCALARS = {'CurrentViewNo', 'CurrentDir'}
TABLES = {'connectData', 'pathData', 'viewPointData', 'viewPointEventData', 'dirData', 'blockEventData', 'animationData'}
NUMERIC_COLUMNS = ('blockId', 'modelId', 'eventId', 'attr')
ROW_FIELDS = {*NUMERIC_COLUMNS, 'modelName', 'name'}
INTEGER = re.compile(r'-?(?:0|[1-9][0-9]{0,8})')
NATIVE_NAME = re.compile(rb'[A-Za-z0-9_]{1,64}')
MAX_LABEL = 1024


def fail(code, message):
    raise FormatError(code, message)


def projected(raw):
    if type(raw) is not bytes:
        fail('variant', 'Contact labels require immutable native bytes')
    for locale in ('en', 'ja'):
        envelope = locale_envelope(locale)
        if raw.startswith(envelope):
            native = decode_native(raw[len(envelope):])
            if not NATIVE_NAME.fullmatch(native.prefix[4:].rstrip(b'\0')):
                fail('variant', 'Contact labels require a known stage name shape')
            return native, envelope
    fail('locale', 'Contact labels need the supported native package envelope')


def checked_literal(value):
    return (
        type(value) is str and len(value) <= MAX_LABEL
        and not any(ord(c) < 32 or ord(c) == 127 for c in value)
    )


class SilverCaseContactLabels:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact The Silver Case Contact label variant')

    def parse(self, raw, config):
        self.validate_config(config)
        native, _ = projected(raw)
        root = parse_json_spans(native.text)
        if (root.kind != 'object' or set(root.value) != SCALARS | TABLES
                or any(root.value[k].kind != 'number' for k in SCALARS)
                or any(root.value[k].kind != 'array' for k in TABLES)):
            fail('variant', 'The Silver Case Contact label stage fields do not match')
        records = root.value['blockEventData'].value
        if not 1 <= len(records) <= 128:
            fail('variant', 'Contact label list is empty or outside its verified budget')
        units, spans, identities = [], [], set()
        for row in records:
            if row.kind != 'object' or set(row.value) != ROW_FIELDS:
                fail('variant', 'Contact label row fields differ from the exact native shape')
            identity = tuple(row.value[k].value for k in NUMERIC_COLUMNS)
            if any(row.value[k].kind != 'number' or not INTEGER.fullmatch(s) for k, s in zip(NUMERIC_COLUMNS, identity)):
                fail('variant', 'Contact label native numeric IDs are invalid')
            if identity in identities or json_literal(row.value['modelName']) is None:
                fail('variant', 'Contact label native IDs or model names are ambiguous')
            identities.add(identity)
            node = row.value['name']
            value = json_literal(node)
            if not checked_literal(value):
                fail('variant', 'Contact visible label differs from a bounded string')
            if not value.strip():
                if int(identity[2]) >= 0:
                    fail('variant', 'Contact event selection is ambiguous')
                continue
            if int(identity[2]) < 0 or identity[3] not in ('7', '10', '11'):
                fail('variant', 'Contact label is outside the known selectable native events')
            key = 'contact:' + ':'.join(identity)
            units.append(Unit(key, value, order=len(units)))
            spans.append(Span(node.start, node.end, tuple(CONTROLS.findall(value))))
        if not units:
            fail('variant', 'Contact label file has no qualified selectable entries')
        return Document(self.format_id, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        if (type(document) is not Document or document.format_id != self.format_id
                or not isinstance(translations, Mapping)):
            fail('contract', 'Expected native Contact document and translations')
        baseline = self.parse(document.raw, config)
        if baseline.units != document.units:
            fail('conflict', 'Contact projection changed since import')
        fields = {u.key: (u, span) for u, span in zip(baseline.units, baseline.state)}
        if not set(translations) <= fields.keys():
            fail('key', 'Unknown Contact label ID')
        edits = []
        for key, value in translations.items():
            unit, span = fields[key]
            if value == unit.source:
                continue
            if not checked_literal(value) or not value.strip() or tuple(CONTROLS.findall(value)) != span.controls:
                fail('controls', 'Keep Contact label controls, bounds and a nonempty literal')
            edits.append((span.start, span.end, json.dumps(value, ensure_ascii=False)))
        if not edits:
            return document.raw
        native, envelope = projected(document.raw)
        pieces, at = [], 0
        for start, end, value in sorted(edits):
            pieces.extend((native.text[at:start], value))
            at = end
        pieces.append(native.text[at:])
        result = envelope + encode(native, ''.join(pieces))
        self.parse(result, config)
        return result
