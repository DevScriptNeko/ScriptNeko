# SPDX-License-Identifier: GPL-3.0-only
"""Exact Highway Blossoms authored UI over Ren'Py's validated PyExpr graph."""
from collections.abc import Mapping
from dataclasses import replace

from .character_names import CharacterNamedRpyc
from .compiled_editable import targets
from .compiled_ui import CompiledDisplayText, our_life_scalar, scalar, ui_spans
from scriptneko.sdk import Document, FormatError


DIALECT='rpyc-8.1.3.23091805-py3-unlocked-literals-menu-selfref-v2'
UI={'variant':DIALECT,'projection':'ui-only'}
CID='vn_renpy_container:highway-blossoms-authored-ui'


class HighwayDisplay(CompiledDisplayText):
    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config)!=UI:
            raise FormatError('config','Expected exact Highway Blossoms UI dialect')

    def spans(self,raw,variant,**options):
        def expression(graph,node):
            leaf=scalar(graph,node)
            if leaf is not None:return leaf
            leaf=our_life_scalar(graph,node)
            if leaf is None:return None
            args=graph.nodes[graph.nodes[node].children[1]]
            return leaf if graph.nodes[args.children[3]].value==3 else None
        return ui_spans(raw,variant,self.cancellation,expression_scalar=expression,**options)


class HighwayAuthoredUI:
    api_version=1
    format_id=CID
    version='1.0.0'

    def __init__(self):
        self.names=CharacterNamedRpyc();self.ui=HighwayDisplay()

    def validate_config(self,config):
        if not isinstance(config,Mapping) or config.get('variant')!=DIALECT:
            raise FormatError('config','Expected exact Highway Blossoms authored UI configuration')
        if set(config)!={'variant'}:self.names.validate_config(config)

    def project(self,raw,config):
        self.validate_config(config)
        story=self.names.parse(raw,config) if set(config)!={'variant'} else None
        ui=self.ui.parse(raw,UI)
        base=story.units if story else ()
        additions=tuple(u for u in ui.units if u.key.startswith('ui-') and not u.key.startswith('ui-string-'))
        if not additions:raise FormatError('variant','No exact Highway Blossoms UI leaves found')
        return story,ui,Document(CID,raw,base+tuple(replace(u,order=len(base)+i) for i,u in enumerate(additions)),None,
                                  story.diagnostics if story else ui.diagnostics)

    def parse(self,raw,config):return self.project(raw,config)[2]

    def render(self,document,translations,config):
        if type(document)is not Document or document.format_id!=CID:
            raise FormatError('snapshot','Expected the original Highway Blossoms UI source')
        story,ui,fresh=self.project(document.raw,config)
        if document!=fresh:raise FormatError('snapshot','Highway Blossoms UI projection changed')
        edits=targets(translations,{u.key for u in fresh.units})
        if document!=fresh:raise FormatError('snapshot','Highway Blossoms UI changed during translation capture')
        raw=document.raw
        if story:
            raw=self.names.render(story,{u.key:edits[u.key] for u in story.units if u.key in edits},config)
        visible={key:value for key,value in edits.items() if key.startswith('ui-')}
        if visible:raw=self.ui.render(self.ui.parse(raw,UI),visible,UI)
        if self.parse(raw,config).units!=tuple(replace(u,source=edits.get(u.key,u.source)) for u in fresh.units):
            raise FormatError('verification','Highway Blossoms changed unrelated UI, story or actors')
        return raw
