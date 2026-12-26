# SPDX-License-Identifier: GPL-3.0-only
"""Editable Seven Days Japanese prose surrounding immutable ruby/emphasis."""

from collections.abc import Mapping
from dataclasses import replace
import re
from unicodedata import category

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span, literal
from .seven_days_guarded_lines import DISPLAY_TAG, EXPRESSION_TAG, JAPANESE_LETTERS, available_guard_lines
from .seven_days_independent_branches import RUBY
from .seven_days_japanese_paired_display import CONFIG as PAIRED_CONFIG, SevenDaysJapanesePairedDisplay
from .seven_days_matched_controls import outer_language_branches
from scriptneko.sdk import FormatError, Unit


FORMAT = 'vn_kirikiri:seven-days-ja-paired-ruby-context'
CONFIG = {'variant': 'seven-days-ja-paired-opaque-ruby-context-v1'}
SPACE_CONFIG = {'variant': 'seven-days-ja-paired-opaque-ruby-context-ideographic-v2'}
ANCHOR_CONFIG = {'variant': 'seven-days-ja-paired-opaque-ruby-context-exact-anchors-v3'}
CONTROL = re.compile(f'(?:{DISPLAY_TAG.pattern}|{RUBY.pattern})')
EXACT_ADDITIONAL_GLYPHS = frozenset('F\u25cf\u3005')


def display(line, *, ideographic_separators=False, exact_anchors=False):
    """Keep the full eruby command and the stock ruby's immediately following glyph."""
    text = line.rstrip('\r\n')
    if text.lstrip().startswith(('@', ';', '*')):
        return None
    cursor = 0
    spans, decorated = [], []
    commands = (*CONTROL.finditer(text), None)
    pending = None
    for number, match in enumerate(commands):
        end = match.start() if match else len(text)
        if cursor > end:
            return None
        gap = text[cursor:end]
        value = gap.strip(' \t')
        if ideographic_separators and value and not value.strip(' \t\u3000'):
            value = ''
        if value:
            if not literal(value):
                return None
            first = cursor + len(gap) - len(gap.lstrip(' \t'))
            spans.append((first, first + len(value), value))
        if match is None:
            break
        content = match[0]
        cursor = match.end()
        if RUBY.fullmatch(content) and any(char in content for char in '&%'):
            return None
        if content.startswith('[ruby '):
            # The two original literal commands remain adjacent and the next
            # actual display glyph stays stock. No edit can consume this anchor.
            following_command = commands[number + 1]
            if (exact_anchors and pending is None and following_command is not None
                    and following_command.start() == cursor and following_command[0].startswith('[ruby ')):
                pending = match.start()
                continue
            following = text[cursor:cursor + 2]
            if (not following or not (JAPANESE_LETTERS.fullmatch(following[0])
                    or exact_anchors and following[0] in EXACT_ADDITIONAL_GLYPHS)
                    or len(following) > 1 and (category(following[1]) in ('Mn', 'Mc', 'Me', 'Cf'))):
                return None
            cursor += 1
            if pending is not None:
                decorated.append((pending, cursor, 'ruby_adjacent_pair_frozen_base_glyph'))
                pending = None
            else:
                kind = ('ruby_exact_additional_base_glyph' if following[0] in EXACT_ADDITIONAL_GLYPHS
                        else 'ruby_next_bmp_japanese_glyph')
                decorated.append((match.start(), cursor, kind))
        elif content.startswith('[eruby '):
            decorated.append((match.start(), cursor, 'eruby_frozen_literal_attributes'))
    return spans, decorated


def paired_scope(lines, opener, older_lines, *, ideographic_separators=False, exact_anchors=False):
    branches = outer_language_branches(lines, opener)
    if branches is None or older_lines.intersection(branches[1]):
        return None, 'baseline_or_unbounded_outer_branch'
    if not any(JAPANESE_LETTERS.search(lines[index]) for index in branches[1]):
        return None, 'no_japanese_alternate'
    parsed = tuple([display(lines[index], ideographic_separators=ideographic_separators,
                            exact_anchors=exact_anchors) for index in part] for part in branches)
    if any(None in parts for parts in parsed):
        return None, 'unsupported_controls_or_ruby_attachment'
    if not any(decoration for _, decoration in parsed[1]):
        return None, 'no_audited_japanese_decoration'
    expressions = tuple(EXPRESSION_TAG.findall(''.join(lines[index] for index in branch)) for branch in branches)
    if expressions[0] != expressions[1]:
        return None, 'different_dynamic_expression_sequence'
    if not any(values for values, _ in parsed[0]):
        return None, 'no_matching_english_visible_literal'
    if not any(values for values, _ in parsed[1]):
        return None, 'decorated_content_only'
    return tuple(zip(branches[1], parsed[1], strict=True)), 'editable_plain_context'


class SevenDaysJapaneseRubyContext(SevenDaysJapanesePairedDisplay):
    format_id = FORMAT
    ideographic_separators = False
    exact_anchors = False

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Seven Days Japanese ruby context')

    def parse(self, raw, config):
        self.validate_config(config)
        stock = SevenDaysJapanesePairedDisplay().parse(raw, PAIRED_CONFIG)
        text = raw[2:].decode('utf-16-le')
        lines = text.splitlines(keepends=True)
        offsets, at = [], 0
        for line in lines:
            offsets.append(at)
            at += len(line)
        base = {int(unit.key.split('-')[1]) - 1 for unit in stock.units}
        old = list(zip(stock.state, stock.units, strict=True))
        for opener in available_guard_lines(lines):
            matches, _ = paired_scope(lines, opener, base, ideographic_separators=self.ideographic_separators,
                                      exact_anchors=self.exact_anchors)
            if matches is None:
                continue
            label = SPEAKER.fullmatch(lines[opener - 1].strip()) if opener else None
            for line, (spans, _) in matches:
                for part, (start, stop, value) in enumerate(spans):
                    key = f'line-{line+1}-ruby-{part}'
                    old.append((Span(key, offsets[line] + start, offsets[line] + stop),
                                Unit(key, value, speaker=label[1] if label else None)))
                    if len(old) > MAX_UNITS:
                        raise FormatError('limit', 'Scenario contains too many editable spans')
        old.sort(key=lambda item: item[0].first)
        return replace(stock, format_id=self.format_id, state=tuple(span for span, _ in old),
                       units=tuple(replace(unit, order=index) for index, (_, unit) in enumerate(old)))


class SevenDaysJapaneseRubyContextIdeographic(SevenDaysJapaneseRubyContext):
    format_id = 'vn_kirikiri:seven-days-ja-paired-ruby-context-ideographic'
    ideographic_separators = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != SPACE_CONFIG:
            raise FormatError('config', 'Select the exact Seven Days Japanese ruby and ideographic separator context')


class SevenDaysJapaneseRubyContextExactAnchors(SevenDaysJapaneseRubyContextIdeographic):
    format_id = 'vn_kirikiri:seven-days-ja-paired-ruby-context-exact-anchors'
    exact_anchors = True

    native_config = {'variant': 'seven-days-stock-ja-stories-v1'}
    marks_config = {'variant': 'seven-days-stock-ja-marks-v1'}

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (ANCHOR_CONFIG, self.native_config, self.marks_config):
            raise FormatError('config', 'Select the exact Seven Days Japanese ruby attachment variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if dict(config) in (self.native_config, self.marks_config):
            from .seven_days_native_story import parse
            return parse(raw, 'ja', self.format_id, marks=dict(config) == self.marks_config)
        return super().parse(raw, config)
