# SPDX-License-Identifier: GPL-3.0-only
"""Exact visible character labels with unchanged story and profile identifiers."""

from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit, json_literal, parse_json_spans
from .articles import LiamsonArticles, fingerprint


ID = 'vn_until_then_articles:character-labels'
VARIANT = 'until-then-character-labels-v1'
NAMES = ('first_name', 'last_name')
LIMIT = 64 * 1024


def config(locale):
    return {'variant': VARIANT, 'locale': locale}


def structure(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError('limit', 'Expected a bounded Until Then character table')
    try:
        text = raw.decode('utf-8-sig', 'strict')
    except UnicodeDecodeError as error:
        raise FormatError('encoding', 'Until Then character labels require strict UTF-8') from error
    root = parse_json_spans(text)
    if root.kind != 'object' or len(root.value) != 61:
        raise FormatError('layout', 'Unexpected Until Then character roster')
    units, spans = [], []
    for actor, row in root.value.items():
        if (not re.fullmatch(r'[A-Za-z0-9_:-]{1,80}', actor) or row.kind != 'object'
                or set(row.value) != {*NAMES, 'fb_profile_uid'}):
            raise FormatError('layout', 'Unexpected Until Then character record')
        for name in NAMES:
            field = row.value[name]
            value = json_literal(field)
            if type(value) is not str or '\0' in value or len(value) > 256:
                raise FormatError('text', 'Expected a bounded Until Then character label')
            if not value.strip():
                continue
            units.append(Unit(f'{actor}/{name}', value, speaker=actor, order=len(units)))
            spans.append((field.start, field.end))
    if len(units) != 118 or len({unit.speaker for unit in units}) != 61:
        raise FormatError('layout', 'Unexpected Until Then editable roster count')
    return text, tuple(units), tuple(spans)


class CharacterLabels(LiamsonArticles):
    format_id = ID

    def validate_config(self, selected):
        if (not isinstance(selected, Mapping) or set(selected) != {'variant', 'locale'}
                or selected['variant'] != VARIANT or type(selected['locale']) is not str
                or selected['locale'] not in self.pins):
            raise FormatError('config', 'Select an exact Until Then character table locale')

    def parse(self, raw, selected):
        self.validate_config(selected)
        text, units, spans = structure(raw)
        if fingerprint(raw, text, units, spans) != self.pins[selected['locale']]:
            raise FormatError('integrity', 'Until Then character or linked account identity changed')
        return Document(ID, raw, units, spans)
