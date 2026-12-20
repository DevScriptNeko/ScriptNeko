# SPDX-License-Identifier: GPL-3.0-only
"""Editable English KAG literals whose branch has its own native controls."""

from collections.abc import Mapping
from dataclasses import replace
import re

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span, literal
from .seven_days_guarded_lines import DISPLAY_TAG, JAPANESE_LETTERS, available_guard_lines, display_spans
from .seven_days_matched_controls import CONFIG as BASE_CONFIG, SevenDaysMatchedControlLines, outer_language_branches
from scriptneko.sdk import FormatError, Unit


ID = 'vn_kirikiri:seven-days-en-independent-branches'
CONFIG = {'variant': 'seven-days-en-independent-branches-v1'}
RUBY_ARGUMENT = r'(?:"[^"\[\]\\\r\n]{1,128}"|[^ \t"\[\]\\\r\n]{1,128})'
RUBY = re.compile(r'\[(?:ruby text=' + RUBY_ARGUMENT + r'|eruby text=' + RUBY_ARGUMENT
                  + r' str=' + RUBY_ARGUMENT + r')\]')
BACKGROUND = re.compile(r'\[bg st="[^"\[\]\\/\r\n]{1,128}" time=[0-9]{1,6}\]')
QUOTED_EDGE = re.compile(r'^\[「\](?:(?P<star>\*)(?P<aside>[^\[\]\*]{1,256})\*\.|(?P<plain>[^\[\]]{1,512}))\[」\]\[c\](?(star)|\])$')
PRELUDE = re.compile(
    r'\[if exp="(?P<guard>f\.[\w]{1,60} == \'[^\'"\[\]\\]{1,128}\')"\]'
    r'\[eval exp ?="(?P<variable>f\.[\w]{1,60}) = \'[^\'"\[\]\\]{1,128}\'"\]\[endif\]'
)


def independent_prints(lines, english, alternate):
    guards = [[], []]
    backgrounds = [[], []]
    projected, opposite = [], []
    for side, branch in enumerate((english,alternate)):
        started_printing = False
        for index in branch:
            native = lines[index]
            line = native.strip()
            if not started_printing and (command := PRELUDE.fullmatch(line)):
                guards[side].append((command['guard'],command['variable']))
                continue
            started_printing = True
            backgrounds[side].extend(BACKGROUND.findall(line))
            if side == 0:
                masked = BACKGROUND.sub(lambda match: '[r]' + ' ' * (len(match[0]) - 3), native)
                spans = display_spans(masked)
                if spans is None and masked == native and (edge := QUOTED_EDGE.fullmatch(line)):
                    group = 'aside' if edge['star'] else 'plain'
                    value = edge[group]
                    if literal(value):
                        indent = len(native) - len(native.lstrip(' \t'))
                        spans = [(indent + edge.start(group), indent + edge.end(group), value)]
                if spans is None or any(native[start:stop] != value for start,stop,value in spans):
                    return ()
                projected.extend((index,start,stop,value) for start,stop,value in spans)
            else:
                visible = DISPLAY_TAG.sub('', RUBY.sub('', BACKGROUND.sub('', line)))
                if '[' in visible or ']' in visible or visible.lstrip().startswith(('@',';','*')):
                    return ()
                opposite.append(visible)
    if (guards[0] != guards[1] or backgrounds[0] != backgrounds[1]
            or not any(JAPANESE_LETTERS.search(text) for text in opposite)):
        return ()
    return tuple(projected)


class SevenDaysIndependentBranches(SevenDaysMatchedControlLines):
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Seven Days independent English branches')

    def parse(self, raw, config):
        self.validate_config(config)
        original = SevenDaysMatchedControlLines().parse(raw, BASE_CONFIG)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        offsets = []
        offset = 0
        for line in lines:
            offsets.append(offset)
            offset += len(line)
        existing = {int(unit.key.split('-', 2)[1]) - 1 for unit in original.units}
        additions = []
        for opener in available_guard_lines(lines):
            branches = outer_language_branches(lines, opener)
            if branches is None or any(index in existing for index in branches[0]):
                continue
            spans = independent_prints(lines, *branches)
            match = SPEAKER.fullmatch(lines[opener - 1].strip()) if opener else None
            for ordinal, (line, start, stop, value) in enumerate(spans):
                key = f'line-{line + 1}-independent-{ordinal}'
                speaker = match[1] if match else None
                additions.append((Span(key, offsets[line] + start, offsets[line] + stop),
                                  Unit(key, value, speaker=speaker)))
        if len(original.units) + len(additions) > MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable spans')
        selected = sorted((*zip(original.state, original.units, strict=True), *additions), key=lambda row: row[0].first)
        return replace(original, format_id=ID, state=tuple(span for span, _ in selected),
                       units=tuple(replace(unit, order=index) for index, (_, unit) in enumerate(selected)))
