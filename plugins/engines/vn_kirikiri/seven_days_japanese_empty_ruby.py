# SPDX-License-Identifier: GPL-3.0-only
"""Editable literals around the one empty ruby in the stock Seven Days scenario."""

from collections.abc import Mapping
from dataclasses import replace

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span
from .seven_days_japanese_ruby_context import (
    ANCHOR_CONFIG,
    SevenDaysJapaneseRubyContextExactAnchors,
    display,
)
from .seven_days_matched_controls import outer_language_branches
from scriptneko.sdk import FormatError, Unit


CONFIG = {'variant': 'seven-days-ja-exact-empty-ruby-v1'}
LINE = 312
ANCHOR = '[ruby text=]\u8276'


class SevenDaysJapaneseEmptyRuby(SevenDaysJapaneseRubyContextExactAnchors):
    format_id = 'vn_kirikiri:seven-days-ja-exact-empty-ruby'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Seven Days empty-ruby scenario')

    def parse(self, raw, config):
        self.validate_config(config)
        document = SevenDaysJapaneseRubyContextExactAnchors().parse(raw, ANCHOR_CONFIG)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        branches = outer_language_branches(lines, 308) if len(lines) > LINE else None
        if (branches is None or tuple(branches[0]) != (309,) or tuple(branches[1]) != (LINE - 1,)
                or SPEAKER.fullmatch(lines[307].strip())):
            raise FormatError('invalid', 'Seven Days empty-ruby branch does not match the stock structure')

        line = lines[LINE - 1].rstrip('\r\n')
        left, anchor, right = line.partition(ANCHOR)
        if not anchor or not right.endswith('[c]') or line.count('[ruby text=]') != 1:
            raise FormatError('invalid', 'Seven Days empty-ruby decoration does not match the stock structure')
        right_offset = len(left) + len(anchor)
        offset = sum(map(len, lines[:LINE - 1]))
        bindings = list(zip(document.state, document.units, strict=True))
        for component, position in ((left, 0), (right[:-3], right_offset)):
            parsed = display(component, ideographic_separators=True, exact_anchors=True)
            if not parsed or len(parsed[0]) != 1 or parsed[1]:
                raise FormatError('invalid', 'Seven Days empty-ruby context is no longer literal')
            (start, end, value), = parsed[0]
            prefix = component[:start].strip(' \t')
            if prefix != ('' if position else '[r]') or component[end:].strip(' \t'):
                raise FormatError('invalid', 'Seven Days empty-ruby context contains an unexpected control')
            key = f'line-{LINE}-empty-ruby-{int(position != 0)}'
            bindings.append((Span(key, offset + position + start, offset + position + end), Unit(key, value)))

        bindings.sort(key=lambda binding: binding[0].first)
        if len(bindings) > MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable spans')
        spans, units = zip(*bindings, strict=True)
        if any(left_span.last > right_span.first for left_span, right_span in zip(spans, spans[1:])):
            raise FormatError('invalid', 'Seven Days empty-ruby context overlaps another editable span')
        return replace(document, format_id=self.format_id, state=spans,
                       units=tuple(replace(unit, order=index) for index, unit in enumerate(units)))
