# SPDX-License-Identifier: GPL-3.0-only
"""Preserve three immediate Sona author names across exact non-speaking tags."""

from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document, FormatError

from .compiled import _attributes, _frame, _same
from .compiled_graph import parse_graph
from .sona_krkr_dialogue import DELAY_VARIANT, EXACT_PAUSE, FRAME, SPEAKER, SonaKrkrDialogue, control_shape, exact_class, statement


FORMAT = 'vn_renpy_container:sona-exact-display-speakers'
VARIANT = 'sona-exact-font-and-pause-author-speakers-v1'
SCENES = {
    'scenario/krkr/1109.rpyc': (DELAY_VARIANT, (
        (55334, 55361, 55379, 55403, '_krkr tag font size:"x1.5"'),
    )),
    'scenario/krkr/1411.rpyc': (EXACT_PAUSE, (
        (24123, 24150, 24168, 24190, '_krkr tag *'),
        (24313, 24340, 24358, 24380, '_krkr tag *'),
    )),
}


def fail(message):
    raise FormatError('edition',message)


def authored_names(raw, scenes):
    graph = parse_graph(_frame(raw,FRAME).payload,symbolic_items=True)
    nodes, names = graph.nodes, {}
    for label, newline, tag, body, expected_tag in scenes:
        if body>=len(nodes):
            fail('The reviewed Sona-Nyl source statement is missing')
        parent = graph.incoming[label]
        if len(parent)!=1 or parent[0][1]<0:
            fail('The reviewed Sona-Nyl speaker has several source paths')
        block, start = parent[0]
        route = (label,newline,tag,body)
        if (nodes[block].kind!='list' or tuple(nodes[block].children[start:start+4])!=route
                or any(graph.incoming[point]!=[(block,index)] for index,point in enumerate(route,start))):
            fail('The reviewed Sona-Nyl source speaker sequence differs')
        owners = graph.incoming[block]
        if len(owners)!=1 or not any(exact_class(graph,node,'Label') and (
                attrs:=_attributes(graph,idx,{})) and attrs[2] and attrs[0]==owners[0][0]
                and attrs[1].get('block')==(block,owners[0][1]) for idx,node in enumerate(nodes)):
            fail('The reviewed Sona-Nyl speaker is outside its original label')
        source = statement(graph,label,{})
        text = statement(graph,body,{})
        attributes = _attributes(graph,tag,{})
        match = SPEAKER.fullmatch(source[1][0]) if source and source[0]=='text' else None
        if (not match or control_shape(match[1],False)!=() or statement(graph,newline,{})!=('newline',None)
                or not exact_class(graph,nodes[tag],'UserStatement')
                or not attributes or not attributes[2] or 'line' not in attributes[1]
                or nodes[attributes[1]['line'][0]].value!=expected_tag
                or not text or text[0]!='text' or SPEAKER.fullmatch(text[1][0])):
            fail('The reviewed Sona-Nyl tag or original source speaker differs')
        names[f'statement-{body:06d}'] = match[1]
    return names


class SonaExactDisplaySpeakers:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def __init__(self):
        self.native = SonaKrkrDialogue()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or config.keys()!={'variant','member'} or config['variant']!=VARIANT
                or type(config['member']) is not str or config['member'] not in SCENES):
            raise FormatError('config','Select an audited Sona-Nyl label carrier')

    def _project(self, raw, config):
        self.validate_config(config)
        variant, positions = SCENES[config['member']]
        native_cfg = {'variant':variant}
        old = self.native.parse(raw,native_cfg)
        names = authored_names(raw,positions)
        if {unit.key for unit in old.units if unit.key in names and unit.speaker is None}!=names.keys():
            fail('The exact Sona-Nyl role projection no longer matches the original units')
        exposed = tuple(replace(u,speaker=names[u.key]) if u.key in names else u for u in old.units)
        return old,native_cfg,replace(old,format_id=self.format_id,units=exposed)

    def parse(self, raw, config):
        return self._project(raw,config)[2]

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('contract','Expected the captured Sona-Nyl source and a translation mapping')
        old, cfg, current = self._project(document.raw,config)
        if not _same(document,current):
            raise FormatError('snapshot','The Sona-Nyl source speaker projection changed')
        encoded = self.native.render(old,translations,cfg)
        if self.parse(encoded,config).units!=tuple(replace(u,source=translations.get(u.key,u.source)) for u in current.units):
            raise FormatError('projection','The edited Sona-Nyl speaker or target changed after reopening')
        return encoded
