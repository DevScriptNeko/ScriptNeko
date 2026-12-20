# SPDX-License-Identifier: GPL-3.0-only
"""One native chapter projection for dialogue and localized location strings."""

from dataclasses import replace
import json

from .grasshopper_message import CONTROLS, SilverCaseMessageTable, Span, decode_projection, fail
from scriptneko.sdk import Unit, json_field, json_literal, parse_json_spans


def location_rows(text):
    """Locate the strictly parsed second table after the duplicate-bearing dic."""
    decoder = json.JSONDecoder(parse_int=str, parse_float=str)

    def skip(position):
        while text[position:position + 1] in (' ', '\t', '\r', '\n'):
            position += 1
        return position

    def token(position):
        try:
            return decoder.raw_decode(text, skip(position))
        except (ValueError, RecursionError):
            fail('json', 'Cannot locate the exact Grasshopper location table')

    root_open = skip(0)
    first_label, first_end = token(root_open + 1)
    _, end = token(skip(first_end) + 1)
    comma = skip(end)
    if first_label != 'dic' or text[comma:comma + 1] != ',':
        fail('variant', 'Expected the native chapter location string table')
    node = parse_json_spans('{' + text[comma + 1:])
    if node.kind != 'object' or set(node.value) != {'stringDic'}:
        fail('variant', 'Expected the native chapter location string table')
    table = json_field(node, 'stringDic')
    if table.kind != 'object' or not 1 <= len(table.value) <= 1024:
        fail('variant', 'Expected a bounded native chapter location table')
    return comma, table.value


class SilverCaseChapterText(SilverCaseMessageTable):
    format_id = 'vn_unity_container:silver-case-chapter-text-json'

    def parse(self, raw, config):
        doc = super().parse(raw, config)
        native, branch, _ = decode_projection(raw)
        offset, rows = location_rows(native.text)
        selected = 'stringEN' if branch == 'messageEN' else 'stringJP'
        units, spans = list(doc.units), list(doc.state)
        for key, row in rows.items():
            if (not 1 <= len(key) <= 128 or row.kind != 'object' or set(row.value) != {'stringEN', 'stringJP'}
                    or any(json_literal(json_field(row, name)) is None for name in ('stringEN', 'stringJP'))):
                fail('variant', 'Unexpected chapter location string fields')
            node = json_field(row, selected)
            original = json_literal(node)
            if len(original) > 40000:
                fail('limit', 'Chapter location text exceeds its bound')
            if not original.strip():
                continue
            units.append(Unit(f'location-{key}', original, order=len(units)))
            spans.append(Span(((offset + node.start, offset + node.end),), tuple(CONTROLS.findall(original))))
        return replace(doc, units=tuple(units), state=tuple(spans))
