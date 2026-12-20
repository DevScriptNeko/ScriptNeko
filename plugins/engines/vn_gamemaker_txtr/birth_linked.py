# SPDX-License-Identifier: GPL-3.0-only
"""Standalone opt-in 1.9.6 companion. Pair only with the published, pinned data.win codec."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from scriptneko.sdk import Document, FormatError
from .birth_confirmation_descriptions_codec import BirthConfirmationDescriptionsText
from .birth_format import HEADER, CONFIG, strg, BirthVngen
from .birth_event_map import EVENTS, NAMES_SHA256, INDEX_SHA256
@dataclass(frozen=True)
class Write:
    event:int
    source:int
    call:int
    operand:int
    kind:str
    literal:int|None

    @property
    def native_key(self):
        return f'strg-{self.source:05d}'

    @property
    def key(self):
        return f'{self.native_key}-inherit-entity0-name-{self.operand:x}'

@dataclass(frozen=True)
class Timeline:
    """Records of actual committed calls only. None represents any missing observation.
    An epoch must change on instance, grid, row, reset or other discontinuity.
    """
    actions:tuple[Write,...]
    linked:tuple[Write,...]
    def setter(self,key,history):
        query=next((x for x in self.linked if x.key==key),None)
        if query is None: raise ValueError('Not an inherited event')
        actions={x.event:x for x in self.actions}
        prior=epoch=last=None
        for obs in history:
            if obs is None:
                prior=epoch=last=None
                continue
            if type(obs) is not tuple or len(obs)!=2: raise ValueError('Expected epoch, event')
            lifetime,event=obs
            if type(lifetime) is not int or lifetime<0 or type(event) is not int or event not in actions:
                raise ValueError('Unknown event or lifetime')
            if lifetime!=epoch:prior=None
            epoch=lifetime
            last=actions[event]
            if last.kind!='previous-replace':prior=last
        if last is None:return None
        if last!=query:raise ValueError('Last observed call is not the selected one')
        return prior

class Linked:
    api_version=1
    format_id='vn_gamemaker_txtr:birth-vngen-inherited-name-reference'
    version='1.0.0'
    validate_config=staticmethod(BirthVngen.validate_config)
    def __init__(self):self.body=BirthConfirmationDescriptionsText()
    def parse(self,raw,config):
        doc=self.body.parse(raw,config)
        start=doc.state[0]
        if sha256(raw[:start]).hexdigest()!=INDEX_SHA256: raise FormatError('layout','Unexpected dialogue index')
        table=strg(raw[start:],HEADER.unpack_from(raw)[1])
        actions=tuple(Write(*a) for a in EVENTS)
        names=sorted({a.literal for a in actions if a.literal is not None})
        if len(actions)!=168 or max(max(names),max(a.source for a in actions))>=len(table):
            raise FormatError('layout','Unexpected event range')
        signature=json.dumps([(i,table[i][2]) for i in names],ensure_ascii=True,separators=(',',':')).encode()
        if sha256(signature).hexdigest()!=NAMES_SHA256 or any('||' in table[a.source][2] for a in actions):
            raise FormatError('layout','Unexpected actor override')
        lookup={u.key:u for u in doc.units}
        active={a.native_key:a for a in actions if a.kind=='previous-replace' and a.native_key in lookup}
        if len(active)!=35 or any(lookup[k].speaker is not None for k in active):
            raise FormatError('layout','Unverified inherited voice in source')
        units=tuple(replace(u,key=active[u.key].key) if u.key in active else u for u in doc.units)
        return replace(doc,format_id=self.format_id,units=units,state=Timeline(actions,tuple(active.values())))
    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('contract','Expected dialogue snapshot and replacements')
        bound=self.parse(document.raw,config)
        if document!=bound or type(document.state) is not Timeline or bound.state!=document.state:
            raise FormatError('snapshot','Dialogue links have changed')
        original=self.body.parse(document.raw,config)
        keys={a.key:b.key for a,b in zip(bound.units,original.units,strict=True)}
        if not set(replacements)<=keys.keys():raise FormatError('key','Unknown dialogue or inherited call')
        result=self.body.render(original,{keys[k]:value for k,value in replacements.items()},config)
        self.parse(result,config)
        return result
