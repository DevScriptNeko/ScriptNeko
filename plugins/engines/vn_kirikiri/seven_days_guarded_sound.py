# SPDX-License-Identifier: GPL-3.0-only
"""Expose text strictly between an identical native sound macro and its clear."""
from collections.abc import Mapping
from dataclasses import replace
import re

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span, literal
from scriptneko.sdk import FormatError, Unit

from .seven_days_guarded_lines import CONFIG as GUARDED_CONFIG
from .seven_days_guarded_lines import JAPANESE_LETTERS, SevenDaysGuardedLines, available_guard_lines


ID = 'vn_kirikiri:seven-days-en-sound-guarded-lines'
CONFIG = {'variant': 'seven-days-en-sound-guarded-lines-v1'}
SOUND_SCENE = re.compile(
    r'[ \t]*(?P<sound>\[se st=(?:"[^"\[\]\\\r\n]{1,120}"|[^\s"\[\]\\\r\n]{1,120})\])'
    r'(?P<display>[^\[\]\r\n]{1,8192})\[c\][ \t]*'
)


def paired_sound_display(lines, opener):
    if opener+4 >= len(lines) or lines[opener+2].strip() != '[else]' or lines[opener+4].strip() != '[endif]':
        return None
    source, alternate = (
        SOUND_SCENE.fullmatch(lines[index].rstrip('\r\n')) for index in (opener+1, opener+3)
    )
    if not source or not alternate or source['sound'] != alternate['sound']:
        return None
    display = source['display']
    text = display.strip(' \t')
    if not literal(text) or not JAPANESE_LETTERS.search(alternate['display']):
        return None
    first = source.start('display') + len(display) - len(display.lstrip(' \t'))
    return first, first+len(text), text


class SevenDaysSoundGuardedLines(SevenDaysGuardedLines):
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the explicit Seven Days sound-guarded display variant')

    def parse(self, raw, config):
        self.validate_config(config)
        original = SevenDaysGuardedLines().parse(raw, GUARDED_CONFIG)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        offsets = []
        offset = 0
        for line in lines:
            offsets.append(offset)
            offset += len(line)
        old_lines = {int(unit.key.split('-', 2)[1])-1 for unit in original.units}
        additions = []
        for opener in available_guard_lines(lines):
            line = opener+1
            if line in old_lines:
                continue
            display = paired_sound_display(lines, opener)
            if display is None:
                continue
            first, last, text = display
            match = SPEAKER.fullmatch(lines[opener-1].strip()) if opener else None
            key = f'line-{line+1}-sound-guarded'
            additions.append((Span(key,offsets[line]+first,offsets[line]+last),
                              Unit(key,text,speaker=match[1] if match else None)))
        if len(original.units)+len(additions) > MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable spans')
        combined = sorted((*zip(original.state,original.units), *additions),key=lambda row:row[0].first)
        return replace(original,format_id=ID,state=tuple(span for span,_ in combined),
                       units=tuple(replace(unit,order=index) for index,(_,unit) in enumerate(combined)))
