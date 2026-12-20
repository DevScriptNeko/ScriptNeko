# SPDX-License-Identifier: GPL-3.0-only
"""Bounded bilingual quiz literals in The Silver Case's native Quiz TextAsset."""
from collections.abc import Mapping
from dataclasses import dataclass
import json


from .grasshopper_message import CONTROLS, decode_native, locale_envelope
from .textasset_v15 import encode
from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans

CONFIG = {'variant': 'silver-case-unity5-quiz-v1'}
FORMAT = 'vn_unity_container:grasshopper-quiz-json'
NAME = b'\x04\0\0\0Quiz'
COLUMNS = {'en': ('questionEN', 'answerEN'), 'ja': ('questionJP', 'answerJP')}
ROWS = {f'QUIZ_{number:03d}0' for number in range(100)}
MAX_FIELD = 4096


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    controls: tuple[str, ...]


def fail(code, message):
    raise FormatError(code, message)


def literals(row, columns):
    question, answers = (json_field(row, key) for key in columns)
    if answers.kind != 'array' or len(answers.value) != 3:
        fail('variant', 'Quiz requires exactly three ordered answers per native language')
    for node in (question, *answers.value):
        value = json_literal(node)
        if (value is None or not value.strip() or len(value) > MAX_FIELD
                or any(ord(c) < 32 and c not in '\r\n\t' or ord(c) == 127 for c in value)):
            fail('variant', 'Invalid quiz question or answer literal')
        yield node


class GrasshopperQuizTable:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact The Silver Case quiz table')

    @staticmethod
    def projected(raw):
        if type(raw) is not bytes:
            fail('variant', 'Quiz requires immutable native bytes')
        for locale in COLUMNS:
            envelope = locale_envelope(locale)
            if raw.startswith(envelope):
                native = decode_native(raw[len(envelope):])
                if native.prefix != NAME:
                    fail('variant', 'Native text asset is not Quiz')
                return native, locale, envelope
        fail('locale', 'Select English or Japanese quiz source')

    def parse(self, raw, config):
        self.validate_config(config)
        native, locale, _ = self.projected(raw)
        root = parse_json_spans(native.text)
        if root.kind != 'object' or set(root.value) != {'quizDic'}:
            fail('variant', 'The native quiz root must only contain quizDic')
        rows = root.value['quizDic']
        if rows.kind != 'object' or set(rows.value) != ROWS:
            fail('variant', 'The native quiz ID set differs from the supported installation')
        units, spans = [], []
        suffixes = ('question', 'answer-0', 'answer-1', 'answer-2')
        allowed = {'answerNo', *(name for pair in COLUMNS.values() for name in pair)}
        for key, row in rows.value.items():
            if row.kind != 'object' or set(row.value) != allowed:
                fail('variant', 'The native quiz row has unknown fields')
            index = row.value['answerNo']
            if index.kind != 'number' or index.value not in ('0', '1', '2'):
                fail('variant', 'The native quiz answer index is invalid')
            branches = {branch: tuple(literals(row, columns)) for branch, columns in COLUMNS.items()}
            for suffix, node in zip(suffixes, branches[locale]):
                units.append(Unit(f'{key}:{suffix}', node.value, order=len(units)))
                spans.append(Span(node.start, node.end, tuple(CONTROLS.findall(node.value))))
        return Document(self.format_id, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        if (type(document) is not Document or document.format_id != self.format_id
                or not isinstance(translations, Mapping)):
            fail('contract', 'Expected native quiz document and translations')
        baseline = self.parse(document.raw, config)
        if baseline.units != document.units:
            fail('conflict', 'Native quiz projection changed since import')
        fields = {u.key: (u, span) for u, span in zip(baseline.units, baseline.state)}
        if not set(translations) <= fields.keys():
            fail('key', 'Unknown quiz question or answer ID')
        edits = []
        for key, value in translations.items():
            unit, span = fields[key]
            if value == unit.source:
                continue
            if (type(value) is not str or not value.strip() or len(value) > MAX_FIELD
                    or any(ord(c) < 32 and c not in '\r\n\t' or ord(c) == 127 for c in value)
                    or tuple(CONTROLS.findall(value)) != span.controls):
                fail('controls', 'Keep native quiz controls, bounds and nonempty literals')
            edits.append((span.start, span.end, json.dumps(value, ensure_ascii=False)))
        if not edits:
            return document.raw
        native, _, envelope = self.projected(document.raw)
        pieces, at = [], 0
        for start, end, value in sorted(edits):
            pieces.extend((native.text[at:start], value))
            at = end
        pieces.append(native.text[at:])
        result = envelope + encode(native, ''.join(pieces))
        self.parse(result, config)
        return result

