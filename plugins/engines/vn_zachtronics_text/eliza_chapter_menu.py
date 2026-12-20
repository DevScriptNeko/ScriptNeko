# SPDX-License-Identifier: GPL-3.0-only
"""Expose the exact Eliza chapter picker labels using the existing CSV literals."""

from dataclasses import replace

from .role_csv import ADJACENT_VARIANT, RoleColumnLiterals
from scriptneko.sdk import FormatError

FORMAT = 'vn_zachtronics_text:eliza-chapter-menu'
CHAPTER_ROWS = (1, 838, 1659, 2602, 3627, 4403)
UNPROVEN_LAST_CHAPTER_ROW = 5515
CHAPTER_KEY = f'row-{UNPROVEN_LAST_CHAPTER_ROW:06d}'
METADATA_ROLES = ('Begin Chapter', 'Set Checkpoint')
ROLES = ('AnotherTherapist', 'Damien', 'Darren', 'Erlend', 'Evelyn', 'Gabriel', 'Hariman', 'Holiday',
         'Mark', 'Maya', 'Narrator', 'Nora', 'Rae', 'Rainer', 'Soren', '', 'Choice')
LOCALES = ('en','hu','ru','de','fr','ja','es','it','zh','pt')


def config(locale):
    return dict(variant=ADJACENT_VARIANT,field_count=12,role_column=0,text_column=2+LOCALES.index(locale),
                roles=[*ROLES,*METADATA_ROLES],neutral_roles=['','Choice',*METADATA_ROLES])


class ElizaChapterMenu(RoleColumnLiterals):
    format_id = FORMAT

    @staticmethod
    def validate_config(settings):
        RoleColumnLiterals.validate_config(settings)
        if (settings['variant'] != ADJACENT_VARIANT or settings['field_count'] != 12 or settings['role_column'] != 0
                or not 2 <= settings['text_column'] <= 11 or tuple(settings['roles']) != (*ROLES,*METADATA_ROLES)
                or tuple(settings['neutral_roles']) != ('','Choice',*METADATA_ROLES)):
            raise FormatError('config','Select the exact ten-column Eliza chapter picker range')

    def parse(self, raw, settings):
        self.validate_config(settings)
        native = super().parse(raw,settings)
        if not any(unit.key==CHAPTER_KEY and unit.speaker is None for unit in native.units):
            raise FormatError('projection','The out-of-scope chapter boundary differs')
        selected = tuple(unit for unit in native.units if unit.key!=CHAPTER_KEY)
        units = tuple(replace(unit,order=order) for order,unit in enumerate(selected))
        spans = tuple(span for span in native.state.spans if span.key!=CHAPTER_KEY)
        return replace(native,units=units,state=replace(native.state,spans=spans))
