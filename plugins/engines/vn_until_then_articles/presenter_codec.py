# SPDX-License-Identifier: GPL-3.0-only
"""Locale-pinned Until Then scene documents shown by the Presenter."""

from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit, json_literal, parse_json_spans
from .articles import LiamsonArticles, fingerprint


ID = 'vn_until_then_articles:presenter-documents'
VARIANT = 'until-then-presenter-documents-v1'
COUNTS = {'ch5sc8': 9, 'ch5sc11': 3, 'ch10sc1': 1, 'lo5sc2': 1}
LIMIT = 64 * 1024


def config(locale):
    return {'variant': VARIANT, 'locale': locale}


def structure(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError('limit', 'Expected a bounded native Presenter document table')
    try:
        text = raw.decode('utf-8-sig', 'strict')
    except UnicodeDecodeError as error:
        raise FormatError('encoding', 'Presenter documents require strict UTF-8') from error
    root = parse_json_spans(text)
    if root.kind != 'object' or set(root.value) != set(COUNTS):
        raise FormatError('layout', 'Expected the four native Presenter document scenes')
    units, spans = [], []
    for scene, fields in root.value.items():
        if fields.kind != 'object' or len(fields.value) != COUNTS[scene]:
            raise FormatError('layout', 'Unexpected Presenter scene document count')
        for key, node in fields.value.items():
            if not re.fullmatch(r'[a-z][a-z0-9_]{1,79}', key):
                raise FormatError('layout', 'Unexpected Presenter document identity')
            value = json_literal(node)
            if type(value) is not str or not value.strip() or '\0' in value or len(value) > 32768:
                raise FormatError('text', 'Expected a bounded nonempty display string')
            units.append(Unit(f'{scene}/{key}', value, order=len(units)))
            spans.append((node.start, node.end))
    return text, tuple(units), tuple(spans)


class PresenterDocuments(LiamsonArticles):
    format_id = ID

    def validate_config(self, selected):
        if (not isinstance(selected, Mapping) or set(selected) != {'variant', 'locale'}
                or selected['variant'] != VARIANT or type(selected['locale']) is not str
                or selected['locale'] not in self.pins):
            raise FormatError('config', 'Select an exact native Presenter document locale')

    def parse(self, raw, selected):
        self.validate_config(selected)
        text, units, spans = structure(raw)
        if fingerprint(raw, text, units, spans) != self.pins[selected['locale']]:
            raise FormatError('integrity', 'Presenter document identities or markup changed')
        return Document(ID, raw, units, spans)
