# SPDX-License-Identifier: GPL-3.0-only
"""Preserve three literal Highway Blossoms source speaker labels."""

import ast
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document, FormatError

from .character_names import CharacterNamedRpyc
from .compiled import _frame, _same, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import exclusive_attrs, symbol
from .highway_timer_captions import HighwayTimerCaptions


SITES = {
    'script/ezmode.rpyc': ((3280,3285,159,'Gramps'),(3322,3327,161,'Gramps')),
    'script/hwb_s18.rpyc': ((11672,11677,544,'Zion'),),
}


def name_map(raw,config):
    graph = parse_graph(_frame(raw,config['variant']).payload,symbolic_items=True)
    results = {}
    member = config['speaker_member']
    for statement,body,line,expected in SITES[member]:
        if statement>=len(graph.nodes) or symbol(graph,statement)!=('renpy.ast','Say'):
            raise FormatError('lineage','The exact Highway Blossoms quoted speaker statement is absent')
        owner, values = exclusive_attrs(graph,statement) or (None,{})
        if not {'who','who_fast','what','filename','linenumber'} <= values.keys():
            raise FormatError('lineage','The exact Highway Blossoms source speaker fields differ')
        identity,edge = values['who']
        speaker = _text_name(graph.nodes[identity])
        if (graph.incoming[identity]!=[(owner,edge)] or values['what'][0]!=body
                or graph.nodes[values['who_fast'][0]].value is not False
                or graph.nodes[values['filename'][0]].value!='game/'+member[:-1]
                or graph.nodes[values['linenumber'][0]].value!=line
                or speaker not in (f'"{expected}"',f"'{expected}'") or ast.literal_eval(speaker)!=expected):
            raise FormatError('lineage','The literal Highway Blossoms native speaker differs')
        results[f'rpyc-slot-02-literal-{body:06d}'] = expected
    return results


class HighwayDirectQuotedSpeakers:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_renpy_container:highway-direct-quoted-speakers'

    @staticmethod
    def native(config):
        if not isinstance(config,Mapping) or config.get('speaker_member') not in SITES:
            raise FormatError('config','Select an exact Highway Blossoms speaker document')
        previous = HighwayTimerCaptions if config['speaker_member']=='script/hwb_s18.rpyc' else CharacterNamedRpyc
        bare = {key:value for key,value in config.items() if key!='speaker_member'}
        return previous(),bare

    def validate_config(self,config):
        previous,bare = self.native(config)
        previous.validate_config(bare)

    def _project(self,raw,config):
        previous,bare = self.native(config)
        document = previous.parse(raw,bare)
        labels = name_map(raw,config)
        if labels.keys()!={u.key for u in document.units if u.key in labels and u.speaker is None}:
            raise FormatError('lineage','The native Highway Blossoms quoted speaker unit no longer matches')
        projected = tuple(replace(u,speaker=labels[u.key]) if u.key in labels else u for u in document.units)
        return previous,bare,document,replace(document,format_id=self.format_id,units=projected)

    def parse(self,raw,config):
        return self._project(raw,config)[3]

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected the captured Highway Blossoms speaker projection')
        previous,bare,native,current = self._project(document.raw,config)
        if not _same(document,current):
            raise FormatError('snapshot','The Highway Blossoms source speaker projection changed')
        encoded = previous.render(native,translations,bare)
        if self.parse(encoded,config).units!=tuple(replace(u,source=translations.get(u.key,u.source)) for u in current.units):
            raise FormatError('projection','The Highway Blossoms source speaker or target changed after reopening')
        return encoded
