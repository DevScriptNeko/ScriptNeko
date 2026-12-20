# SPDX-License-Identifier: GPL-3.0-only
"""Extend exact Chrono name-layer ownership over literal page waits and cue."""

from collections import defaultdict
from dataclasses import replace

from plugins.vn_chrono_roles_161.formats import (
    ChronoAdjacentAdditionalRoles, ChronoExtendedAdditionalRoles, ChronoInterfaceAdditionalRoles,
)
from plugins.vn_chrono_roles_161.literal_continuations import ChronoDirectLiteralRoles, ChronoRetainedLiteralRoles
from plugins.vn_kirikiri.chrono_conditional_speakers import ChronoAdjacentRoles, ChronoExtendedRoles, ChronoInterfaceRoles
from plugins.vn_kirikiri.chrono_jotter import INLINE_CONTROL
from plugins.vn_kirikiri.chrono_jotter_direct_ui import ChronoInterface
from plugins.vn_kirikiri.scenario import KagScenario


CUE = '@se storage="s(55).wav"'


def continuing_names(document, encoding):
    text, _, _ = KagScenario._decode(document.raw, encoding)
    units = defaultdict(list)
    for unit in document.units:
        if unit.key.startswith('line-'):
            units[int(unit.key.split('-')[1]) - 1].append(unit)

    named, after_wait, single_cue, opened_blank = None, False, False, False
    assignments, proved_blank = {}, set()
    lines = [line.strip() for line in text.splitlines()]
    for position, line in enumerate(lines):
        if position not in units:
            if line == CUE and after_wait and not single_cue:
                single_cue = True
            else:
                named, after_wait, single_cue, opened_blank = None, False, False, line == '@dia'
            continue
        current = units[position]
        if '[' in INLINE_CONTROL.sub('', line).replace('[[', '') or line.startswith(('@', '*', ';')):
            named, after_wait, single_cue, opened_blank = None, False, False, False
            continue
        observed = {unit.speaker for unit in current}
        if len(observed) == 1 and None not in observed:
            named, opened_blank = observed.pop(), False
        elif observed == {None} and after_wait and single_cue:
            if named:
                assignments.update((unit.key, named) for unit in current)
            elif opened_blank:
                proved_blank.update(unit.key for unit in current)
        elif not (opened_blank and position > 0 and lines[position - 1] == '@dia'):
            named, opened_blank = None, False
        after_wait, single_cue = line.endswith('[w]'), False
        if not after_wait:
            named, opened_blank = None, False
    return assignments, proved_blank


def project(document, config):
    roles, _ = continuing_names(document, config['encoding'])
    return replace(document, units=tuple(replace(unit, speaker=roles[unit.key]) if unit.key in roles else unit
                                         for unit in document.units))


class PageNames:
    def parse(self, raw, config):
        return project(super().parse(raw, config), config)


class AdjacentNames(PageNames, ChronoAdjacentRoles):
    format_id = 'vn_chrono_page_roles:adjacent'


class ExtendedNames(PageNames, ChronoExtendedRoles):
    format_id = 'vn_chrono_page_roles:extended'


class DirectNames(PageNames, ChronoInterfaceRoles):
    format_id = 'vn_chrono_page_roles:direct'


class BaseDirectNames(PageNames, ChronoInterface):
    format_id = 'vn_chrono_page_roles:base-direct'


class AdditionalAdjacentNames(PageNames, ChronoAdjacentAdditionalRoles):
    format_id = 'vn_chrono_page_roles:additional-adjacent'


class AdditionalExtendedNames(PageNames, ChronoExtendedAdditionalRoles):
    format_id = 'vn_chrono_page_roles:additional-extended'


class AdditionalDirectNames(PageNames, ChronoInterfaceAdditionalRoles):
    format_id = 'vn_chrono_page_roles:additional-direct'


class LiteralDirectNames(PageNames, ChronoDirectLiteralRoles):
    format_id = 'vn_chrono_page_roles:literal-direct'


class RetainedLiteralDirectNames(PageNames, ChronoRetainedLiteralRoles):
    format_id = 'vn_chrono_page_roles:literal-retained-direct'


UPGRADE = {adapter.__bases__[1].format_id: adapter for adapter in (
    AdjacentNames, ExtendedNames, DirectNames, BaseDirectNames, AdditionalAdjacentNames,
    AdditionalExtendedNames, AdditionalDirectNames, LiteralDirectNames, RetainedLiteralDirectNames,
)}
