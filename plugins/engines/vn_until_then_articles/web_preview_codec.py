# SPDX-License-Identifier: GPL-3.0-only
"""Exact page and link-preview metadata in Until Then's web database."""

from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit, json_literal, parse_json_spans
from .articles import LiamsonArticles, fingerprint


ID = 'vn_until_then_articles:web-previews'
VARIANT = 'until-then-web-previews-v1'
LABELS = ('title', 'description')
LIMIT = 128 * 1024
KNOWN_FIELDS = {'title', 'description', 'display', 'scene'}
DOMAINS = {'doogle.com.ph', 'liamsontimes.com.ph', 'mindsalike.com.ph', 'landimu.com.ph'}


def config(locale):
    return {'variant': VARIANT, 'locale': locale}


def page_nodes(node, path):
    if node.kind != 'object' or not 0 < len(path) <= 5:
        raise FormatError('layout', 'Unexpected Until Then website path depth or data type')
    if path[-1] == '.':
        if set(LABELS) - set(node.value) or set(node.value) - KNOWN_FIELDS:
            raise FormatError('layout', 'Unexpected Until Then web model fields')
        yield path, node
        return
    for component, item in node.value.items():
        if not re.fullmatch(r'[a-zA-Z0-9._-]{1,128}', component) or component == '..':
            raise FormatError('layout', 'Unexpected Until Then web model route')
        yield from page_nodes(item, (*path, component))


def structure(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError('limit', 'Expected a bounded Until Then web model database')
    try:
        text = raw.decode('utf-8-sig', 'strict')
    except UnicodeDecodeError as error:
        raise FormatError('encoding', 'Until Then web model databases require strict UTF-8') from error
    root = parse_json_spans(text)
    if root.kind != 'object' or set(root.value) != DOMAINS:
        raise FormatError('layout', 'Unexpected Until Then web database domains')
    units, spans, models = [], [], []
    for domain, node in root.value.items():
        for path, model in page_nodes(node, (domain,)):
            models.append('/'.join(path))
            for key in LABELS:
                field = model.value[key]
                value = json_literal(field)
                if type(value) is not str or '\0' in value or len(value) > 32768:
                    raise FormatError('text', 'Expected a bounded native web display string')
                if not value.strip():
                    continue
                units.append(Unit('/'.join((*path, key)), value, order=len(units)))
                spans.append((field.start, field.end))
    if len(models) != 36 or len(units) != 64:
        raise FormatError('layout', 'Unexpected Until Then native web model count')
    return text, tuple(units), tuple(spans), tuple(models)


class WebPreviews(LiamsonArticles):
    format_id = ID

    def validate_config(self, selected):
        if (not isinstance(selected, Mapping) or set(selected) != {'variant', 'locale'}
                or selected['variant'] != VARIANT or type(selected['locale']) is not str
                or selected['locale'] not in self.pins):
            raise FormatError('config', 'Select an exact native Until Then web locale')

    def parse(self, raw, selected):
        self.validate_config(selected)
        text, units, spans, _ = structure(raw)
        if fingerprint(raw, text, units, spans) != self.pins[selected['locale']]:
            raise FormatError('integrity', 'Until Then web route, display control or scene metadata changed')
        return Document(ID, raw, units, spans)
