# SPDX-License-Identifier: GPL-3.0-only
"""Project the locally qualified Ren'Py narrator continuations for Amrilato."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Cancellation, Document, FormatError

from .arcade_continuation import alias, field
from .character_names import CharacterNamedRpyc
from .compiled import TRANSLATE_SAY_VARIANT, _frame, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol


CODEC = 'vn_renpy_container:amrilato-narrator-continuations'
HASH = re.compile(r'[a-f0-9]{64}')
SAY = ('renpy.ast','TranslateSay')


class AmrilatoNarratorContinuations:
    api_version = 1
    format_id = CODEC
    version = '1.0.0'

    def __init__(self,cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.parent = CharacterNamedRpyc()

    def configuration(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','names','definitions','narration_links'}
                or config['variant']!=TRANSLATE_SAY_VARIANT):
            raise FormatError('config','Expected the Amrilato native narrator projection')
        links = config['narration_links']
        if (not isinstance(links,Mapping) or not 1<=len(links)<=18
                or any(not isinstance(key,str) or not isinstance(value,str) or key==value
                       or not HASH.fullmatch(key) or not HASH.fullmatch(value) for key,value in links.items())):
            raise FormatError('config','Invalid exact narrator source pairs')
        native = {key:config[key] for key in ('variant','names','definitions')}
        self.parent.validate_config(native)
        return native,dict(links)

    def validate_config(self,config):
        self.configuration(config)

    def project(self,original,links):
        frame = _frame(original.raw,TRANSLATE_SAY_VARIANT)
        graph = parse_graph(frame.payload,self.cancellation,symbolic_items=True,ascii_int=True)
        matched = {}
        required = links.keys()|set(links.values())
        for number in range(len(graph.nodes)):
            self.cancellation.check()
            if symbol(graph,number)!=SAY:
                continue
            identifier = field(graph,number,'identifier')
            name = _text_name(graph.nodes[identifier]) if identifier is not None else None
            if name is None or (identity:=sha256(name.encode()).hexdigest()) not in required:
                continue
            if identity in matched:
                raise FormatError('speaker','Ambiguous Amrilato narrator source identity')
            who = field(graph,number,'who')
            what = field(graph,number,'what')
            if who is None or what is None:
                raise FormatError('speaker','Missing Amrilato narrator source field')
            matched[identity] = (f'rpyc-slot-{frame.slot:02d}-literal-{what:06d}',
                                 graph.nodes[who].kind=='none',alias(graph,number))
        if matched.keys()!=required:
            raise FormatError('speaker','An audited Amrilato narrator source is missing')
        editable = {unit.key:unit for unit in original.units}
        continuations = set()
        for child,parent in links.items():
            target,_,speaker = matched[child]
            preceding,anonymous,_ = matched[parent]
            if (speaker!='extend' or not anonymous or target not in editable or preceding not in editable
                    or editable[target].speaker!='extend' or editable[preceding].speaker is not None):
                raise FormatError('speaker','Native Amrilato narrator roles differ from their qualified source')
            continuations.add(target)
        units = tuple(replace(unit,speaker=None) if unit.key in continuations else unit for unit in original.units)
        return Document(CODEC,original.raw,units,None,original.diagnostics)

    def parse(self,raw,config):
        native,links = self.configuration(config)
        return self.project(self.parent.parse(raw,native),links)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=CODEC:
            raise FormatError('snapshot','Expected the original Amrilato narrator projection')
        native,links = self.configuration(config)
        original = self.parent.parse(document.raw,native)
        projected = self.project(original,links)
        if document!=projected:
            raise FormatError('snapshot','Amrilato narrator projection differs from its source')
        edits = targets(translations,{unit.key for unit in projected.units})
        if document!=projected:
            raise FormatError('snapshot','Amrilato narrator projection changed during capture')
        output = self.parent.render(original,edits,native)
        fresh = self.parse(output,config)
        if fresh.units!=tuple(replace(unit,source=edits.get(unit.key,unit.source)) for unit in projected.units):
            raise FormatError('speaker','Native Amrilato export changed narrator metadata')
        return output
