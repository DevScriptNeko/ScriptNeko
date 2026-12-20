# SPDX-License-Identifier: GPL-3.0-only
"""Private opt-in typed speaker links and timed punctuation for Birth ME Code."""
from dataclasses import replace
from hashlib import sha256
from collections.abc import Mapping
from scriptneko.sdk import Document, Unit, FormatError, GameAssetError
from .birth_control_title_codec import BirthFlowchartFamilyArchive
from .birth_format import HEADER, strg
from .birth_shared_dialogue_roles import original_actor
from .birth_linked import Linked
from .birth_pause_map import PAUSES

def validate(slot,value):
    size,digest,positions,_=PAUSES[slot]
    if type(value) is not str or len(value)!=size or not value.isascii():
        raise FormatError('literal','Expected the same number of ASCII characters in the timed line')
    canonical=bytearray(value.encode())
    for i in positions:
        if value[i] not in '.!?':raise FormatError('literal','Only punctuation can replace timed pause marks')
        canonical[i]=46
    if sha256(canonical).hexdigest()!=digest:
        raise FormatError('control','Pause timing, whitespace and puzzle digits must remain unchanged')

class Timed(Linked):
    format_id='vn_gamemaker_txtr:birth-vngen-linked-timed'
    def project(self,raw,config):
        d=super().parse(raw,config)
        start=HEADER.size+HEADER.unpack_from(raw)[2]
        table=strg(raw[start:],HEADER.unpack_from(raw)[1])
        fields=list(d.units)
        extra={}
        by_source={w.source:w for w in d.state.actions if w.kind=='previous-replace'}
        linked=list(d.state.linked)
        for slot,(_,_,_,calls) in PAUSES.items():
            value=table[slot][2]
            validate(slot,value)
            for role,addr,call,actor,digest in calls:
                key=f'strg-{slot:05d}'
                speaker=None
                if role=='named':
                    key+=f'-call-{addr:x}'
                    try:speaker=original_actor(table,actor,digest)
                    except GameAssetError as error:raise FormatError('layout','Timed source actor changed') from error
                elif role=='previous-replace':
                    action=by_source[slot]
                    if action.call!=call:raise FormatError('layout','Inherited timed event changed')
                    key=action.key
                    linked.append(action)
                fields.append(Unit(key,value,speaker=speaker,order=len(fields)))
                extra[key]=slot
        if len(set(u.key for u in fields))!=9105 or len(extra)!=9 or len(linked)!=37:
            raise FormatError('layout','Unexpected timed event inventory')
        return replace(d,units=tuple(fields),state=(start,replace(d.state,linked=tuple(linked)))),extra
    def parse(self,raw,config):
        return self.project(raw,config)[0]
    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('contract','Expected timed dialogue snapshot')
        bound,extra=self.project(document.raw,config)
        if bound!=document or bound.state!=document.state:raise FormatError('snapshot','Changed timed links')
        adapter=Linked()
        original=adapter.parse(bound.raw,config)
        base=adapter.render(original,{k:v for k,v in replacements.items() if k not in extra},config)
        start=bound.state[0]
        table=strg(base[start:],HEADER.unpack_from(base)[1])
        updated=bytearray(base)
        seen={}
        for key,value in replacements.items():
            if key not in extra:continue
            slot=extra[key]
            validate(slot,value)
            if slot in seen and seen[slot]!=value:raise FormatError('shared_slot_conflict','All occurrences share one timed line',key)
            seen[slot]=value
            at=start+table[slot][0]+4
            updated[at:at+len(value)]=value.encode('ascii')
        raw=bytes(updated)
        self.parse(raw,config)
        return raw

class TimedArchive(BirthFlowchartFamilyArchive):
    codec_id='vn_gamemaker_txtr:form-birth-vngen-linked-timed'
    def __init__(self,checkpoint=lambda:None):
        super().__init__(checkpoint)
        self.codec.text=Timed()
    def _index(self,physical,size,digest):
        return replace(super()._index(physical,size,digest),codec_id=self.codec_id)
