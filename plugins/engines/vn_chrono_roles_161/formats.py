# SPDX-License-Identifier: GPL-3.0-only
"""Project source names across qualified foreground or screen-motion tags."""

from dataclasses import replace
import re

from plugins.vn_kirikiri.chrono_conditional_speakers import (
    ChronoAdjacentRoles, ChronoExtendedRoles, ChronoInterfaceRoles, stable_foreground,
)
from plugins.vn_kirikiri.chrono_jotter import INLINE_CONTROL, SPEAKER_CALL
from plugins.vn_kirikiri.chrono_jotter_extended import CALL
from plugins.vn_kirikiri.scenario import KagScenario


QUAKE_ATTRIBUTE = re.compile(r'\s+(time|hmax|vmax)=(?:"([0-9]{1,5})"|([0-9]{1,5}))')


def literal_quake(line):
    if not line.startswith('@quake '):
        return False
    position = len('@quake')
    seen = set()
    for field in QUAKE_ATTRIBUTE.finditer(line, position):
        key = field[1]
        if field.start() != position or key in seen:
            return False
        seen.add(key)
        position = field.end()
    return bool(seen) and position == len(line)


def actor(lines, index):
    if index < 2 or '[' in INLINE_CONTROL.sub('', lines[index]).replace('[[', ''):
        return None
    previous = lines[index - 1].strip()
    if literal_quake(previous):
        source = lines[index - 2].strip()
        if index >= 3 and stable_foreground(source):
            source = lines[index - 3].strip()
        named = SPEAKER_CALL.fullmatch(source)
        return named[1] if named else None
    if index >= 3 and stable_foreground(previous) and stable_foreground(lines[index - 2].strip()):
        source = lines[index - 3].strip()
        if named := SPEAKER_CALL.fullmatch(source):
            return named[1]
        if CALL.fullmatch(source):
            return '？'
    return None


def extended(document, encoding):
    text, _, _ = KagScenario._decode(document.raw, encoding)
    lines = text.splitlines()
    units = []
    for unit in document.units:
        if unit.speaker is None and not unit.key.startswith('ui-'):
            index = int(unit.key.split('-')[1]) - 1
            if name := actor(lines, index):
                unit = replace(unit, speaker=name)
        units.append(unit)
    return replace(document, units=tuple(units))


class ChronoInterfaceAdditionalRoles(ChronoInterfaceRoles):
    format_id = 'vn_chrono_roles_161:direct-ui'

    def parse(self, raw, config):
        return extended(super().parse(raw, config), config['encoding'])


class ChronoExtendedAdditionalRoles(ChronoExtendedRoles):
    format_id = 'vn_chrono_roles_161:extended'

    def parse(self, raw, config):
        return extended(super().parse(raw, config), config['encoding'])


class ChronoAdjacentAdditionalRoles(ChronoAdjacentRoles):
    format_id = 'vn_chrono_roles_161:adjacent'

    def parse(self, raw, config):
        return extended(super().parse(raw, config), config['encoding'])
