# SPDX-License-Identifier: GPL-3.0-only
"""One native pscript.dat document for the reviewed Ciconia UI fields."""
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document

from .ciconia_display_cues import CONFIG as STORY_CONFIG, CiconiaDisplayCues
from .music_room_titles import CONFIG as MUSIC_CONFIG, CiconiaMusicRoomTitles
from .scenario_jump_choices import CONFIGS as MENU_CONFIGS, CiconiaScenarioJumpChoices, require


FORMAT = 'vn_ponscripter:ciconia-story-and-reviewed-ui'
CONFIGS = {locale:{'variant':'exact-ciconia-story-and-reviewed-ui-v1','source_locale':locale}
           for locale in ('en','ja')}


def locale_for(config):
    options = dict(config) if isinstance(config,Mapping) else {}
    locale = options.get('source_locale')
    require(type(locale) is str and locale in CONFIGS and options==CONFIGS[locale],
            'config','Choose the exact English or Japanese Ciconia UI recipe')
    return locale


class CiconiaStoryAndReviewedUi:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    def __init__(self):
        self.story = CiconiaDisplayCues()
        self.menu = CiconiaScenarioJumpChoices()
        self.music = CiconiaMusicRoomTitles()

    @staticmethod
    def validate_config(config):
        locale_for(config)

    def components(self,locale):
        if locale=='ja':
            return ((self.menu,MENU_CONFIGS[locale]),)
        return ((self.story,STORY_CONFIG),(self.menu,MENU_CONFIGS[locale]),(self.music,MUSIC_CONFIG))

    def parse(self,raw,config):
        locale = locale_for(config)
        units = [unit for codec,settings in self.components(locale) for unit in codec.parse(raw,settings).units]
        require(len({unit.key for unit in units})==len(units),'lineage','The Ciconia component text keys collide')
        return Document(self.format_id,raw,tuple(replace(unit,order=order) if unit.order!=order else unit
                                                 for order,unit in enumerate(units)),locale)

    def render(self,document,translations,config):
        locale = locale_for(config)
        require(type(document) is Document and document.state==locale,
                'snapshot','The native Ciconia UI snapshot changed')
        fresh = self.parse(document.raw,config)
        require(fresh==document,'snapshot','The native Ciconia UI snapshot changed')
        require(isinstance(translations,Mapping) and len(translations)<=len(fresh.units),
                'text','Provide only text from the selected Ciconia source language')
        targets = dict(translations)
        require(targets.keys()<={unit.key for unit in fresh.units},'unknown_key',
                'The target is outside the selected Ciconia source language and reviewed scope')
        raw = document.raw
        for codec,settings in self.components(locale):
            if not targets:
                break
            native = codec.parse(raw,settings)
            selected = {unit.key:targets.pop(unit.key) for unit in native.units if unit.key in targets}
            if selected:
                raw = codec.render(native,selected,settings)
        require(not targets,'lineage','Ciconia component edits did not close over all selected keys')
        return raw
