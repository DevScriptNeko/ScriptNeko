# SPDX-License-Identifier: GPL-3.0-only
"""Expose the voiced English literal in the verified nested KAG guard."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span
from .seven_days_gameplay_lines import CONFIG as GAMEPLAY_CONFIG, SevenDaysGameplayLines, span
from .seven_days_guarded_lines import available_guard_lines
from scriptneko.sdk import FormatError, Unit


ID = 'vn_kirikiri:seven-days-en-voiced-gameplay-lines'
CONFIG = {'variant': 'seven-days-en-voiced-gameplay-lines-v1'}
GUARD_DIGEST = '8f63b1cb3c397230bf2467d76f0984f9ec3447e07dc7d7e0fc5987e40549964a'
DISPLAY = re.compile(r'\[「\](?P<text>[^\[\]\r\n]{1,8192})\[」\]\[c\]\[endif\]')


def voiced_line(lines, opener):
    row = opener + 1
    if row < 5 or row + 7 > len(lines):
        return None
    match = DISPLAY.fullmatch(lines[row].strip(' \t\r\n'))
    cue = SPEAKER.fullmatch(lines[opener - 1].strip())
    if match is None or cue is None:
        return None
    indent = len(lines[row]) - len(lines[row].lstrip(' \t'))
    first, last = (indent + offset for offset in match.span('text'))
    local = lines[row - 5:row + 7]
    local[5] = lines[row][:first] + lines[row][last:]
    if sha256(''.join(local).encode('utf-16-le')).hexdigest() != GUARD_DIGEST:
        return None
    return span(row, lines[row], match, cue[1])


class SevenDaysVoicedGameplayLines(SevenDaysGameplayLines):
    format_id = ID

    native_config = {'variant': 'seven-days-stock-en-stories-v1'}
    marks_config = {'variant': 'seven-days-stock-en-marks-v1'}

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (CONFIG, self.native_config, self.marks_config):
            raise FormatError('config', 'Select the exact Seven Days voiced gameplay projection')

    def parse(self, raw, config):
        self.validate_config(config)
        if dict(config) in (self.native_config, self.marks_config):
            from .seven_days_native_story import parse
            return parse(raw, 'en', self.format_id, marks=dict(config) == self.marks_config)
        baseline = SevenDaysGameplayLines().parse(raw, GAMEPLAY_CONFIG)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        proven = [value for opener in available_guard_lines(lines)
                  if (value := voiced_line(lines, opener)) is not None]
        if not proven:
            return replace(baseline, format_id=ID)
        if len(proven) != 1:
            raise FormatError('syntax', 'Repeated exact voiced gameplay block')
        if len(baseline.units) == MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable gameplay spans')
        row, first, last, source, speaker = proven[0]
        key = f'line-{row + 1}-voiced-residual'
        offset = sum(map(len, lines[:row]))
        native = Span(key, offset + first, offset + last)
        if any(item.first < native.last and native.first < item.last for item in baseline.state):
            raise FormatError('syntax', 'Overlapping voiced gameplay span')
        records = [*zip(baseline.state, baseline.units, strict=True), (native, Unit(key, source, speaker=speaker))]
        records.sort(key=lambda entry: entry[0].first)
        return replace(baseline, format_id=ID, state=tuple(item for item, _ in records),
                       units=tuple(replace(unit, order=index) for index, (_, unit) in enumerate(records)))
