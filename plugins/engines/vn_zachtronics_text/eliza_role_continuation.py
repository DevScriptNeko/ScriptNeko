# SPDX-License-Identifier: GPL-3.0-only
"""Private continuation projection over the non-spoken Eliza controls verified in the player."""

from dataclasses import replace

from .csv_wire import rows

from .eliza_chapter_menu import ElizaChapterMenu, ROLES

FORMAT = 'vn_zachtronics_text:eliza-safe-role-continuations'
SAFE_CONTROLS = frozenset(('Play Sound','Stop Sound','Set Background Frame'))
NAMED = frozenset(ROLES)-{'','Choice'}


class ElizaRoleContinuation(ElizaChapterMenu):
    format_id = FORMAT

    def parse(self, raw, settings):
        found = super().parse(raw,settings)
        existing = {unit.key:unit for unit in found.units}
        authored = {}
        previous = None
        traversed = False
        for row,cells in rows(found.state.text):
            key = f'row-{row:06d}'
            kind = cells[0].value
            unit = existing.get(key)
            if kind in SAFE_CONTROLS:
                traversed = previous is not None
            elif kind in NAMED:
                previous = unit.speaker if unit and unit.speaker==kind else None
                traversed = False
            elif kind=='' and unit:
                if traversed and unit.speaker is None and previous is not None:
                    authored[key] = previous
            else:
                previous = None
                traversed = False
        units = tuple(replace(unit,speaker=authored[unit.key]) if unit.key in authored else unit
                      for unit in found.units)
        return replace(found,units=units)
