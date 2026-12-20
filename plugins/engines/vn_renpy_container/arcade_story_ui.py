# SPDX-License-Identifier: GPL-3.0-only
"""Join original named dialogue and independently qualified Arcade UI fields."""
from collections.abc import Mapping
from dataclasses import replace

from .character_names import CharacterNamedRpyc
from .compiled_editable import targets
from .compiled_ui import CompiledDisplayText
from scriptneko.sdk import Document, FormatError


CID='vn_renpy_container:arcade-named-story-ui'
STORY='rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4'
UI={'variant':'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5','projection':'ui-only'}


class ArcadeNamedStoryUI:
    api_version=1
    format_id=CID
    version='1.0.0'

    def __init__(self):
        self.story=CharacterNamedRpyc()
        self.ui=CompiledDisplayText()

    def validate_config(self, config):
        if not isinstance(config,Mapping) or config.get('variant')!=STORY:
            raise FormatError('config','Expected the exact Arcade Spirits named dialogue dialect')
        self.story.validate_config(config)

    def projection(self,raw,config):
        self.validate_config(config)
        origin=self.story.parse(raw,config)
        ui=self.ui.parse(raw,UI)
        fields=tuple(u for u in ui.units if u.key.startswith('ui-'))
        story_keys={u.key for u in origin.units}
        if not fields or story_keys.intersection(u.key for u in fields):
            raise FormatError('variant','Expected disjoint Arcade Spirits authored story and UI leaves')
        units=origin.units+tuple(replace(u,order=len(origin.units)+index) for index,u in enumerate(fields))
        return origin,ui,Document(CID,origin.raw,units,None,origin.diagnostics)

    def parse(self,raw,config):
        return self.projection(raw,config)[2]

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=CID:
            raise FormatError('snapshot','Expected the original Arcade Spirits story and UI document')
        story,ui,fresh=self.projection(document.raw,config)
        if document!=fresh:
            raise FormatError('snapshot','Arcade Spirits story and UI projection changed')
        edits=targets(translations,{u.key for u in fresh.units})
        if document!=fresh:
            raise FormatError('snapshot','Arcade Spirits projection changed during translation capture')
        narrative={u.key:edits[u.key] for u in story.units if u.key in edits}
        visible={key:value for key,value in edits.items() if key.startswith('ui-')}
        raw=self.story.render(story,narrative,config)
        if visible:
            raw=self.ui.render(self.ui.parse(raw,UI),visible,UI)
        confirmed=self.parse(raw,config)
        if confirmed.units!=tuple(replace(u,source=edits.get(u.key,u.source)) for u in fresh.units):
            raise FormatError('verification','Combined edit changed other Arcade Spirits fields or actor links')
        return raw
