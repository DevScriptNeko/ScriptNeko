# SPDX-License-Identifier: GPL-3.0-only
"""Exact LOOPERS English chapter title rows and authored speaker labels."""
from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import Document, Unit

from .kanon_speakers import preserve_speaker
from .loopers_dialogue import LoopersDialogue, U16, editable, fail, records, unpack
from .script import _Field, _read_string
from .voice_dialogue import LucaVoiceDialogue

ID="vn_luca:loopers-english-titles-dialogue"
CONFIG={"variant":"loopers-english-chapter-and-speaker-v1"}
NATIVE={"variant":"loopers-english-voice-relocation-v1"}
ROLES=re.compile(r"^[A-Za-z][A-Za-z &'\-]{0,31}$")


class LoopersEnglishTitlesDialogue(LoopersDialogue):
    format_id=ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail("config","Select exact LOOPERS English story and title fields")

    def parse(self,raw,config):
        self.validate_config(config)
        _,native,_=unpack(raw)
        if len(native)>=4 and native[2]==29:
            return self.parse_titles(raw,native)
        source=LoopersDialogue().parse(raw,NATIVE)
        entries,branches,fields=source.state
        units=[]
        spans=[]
        for unit,(key,order,start,end) in zip(source.units,fields,strict=True):
            if key!=unit.key or order!=unit.order:
                fail("snapshot","LOOPERS original message field identities differ")
            spans.append(_Field(key,start,end,"utf-8",unit.source))
            tagged=unit.source.split("@",2)
            if len(tagged)==3 and not tagged[0] and ROLES.fullmatch(tagged[1]):
                if unit.speaker is None or unit.speaker in ("Misc (Male)","Misc (Female)"):
                    unit=replace(unit,speaker=tagged[1])
            units.append(unit)
        return Document(ID,raw,tuple(units),(entries,branches,tuple(spans)))

    @staticmethod
    def parse_titles(raw,native):
        rows=records(native)
        if len(rows)!=51:
            fail("variant","Expected all 51 original chapter title locale rows")
        units,fields=[],[]
        for i,row in enumerate(rows):
            identifier=201+i
            if (row.opcode!=29 or row.stop-row.params<6 or U16.unpack_from(native,row.params)[0]!=identifier):
                fail("variant","LOOPERS chapter title identifiers or framing changed")
            pointer,(_,start,end,kind,value)=_read_string(native,row.params+2,row.stop,"utf-16-le","title")
            if pointer!=row.stop or not editable(value,value):
                fail("variant","Unexpected LOOPERS chapter title text layout")
            if i % 3==1:
                key=f"title-{identifier}"
                units.append(Unit(key,value,order=i))
                fields.append(_Field(key,start,end,kind,value))
        return Document(ID,raw,tuple(units),(rows,{},tuple(fields)))

    @staticmethod
    def editable(source,target):
        return preserve_speaker(editable,source,target)

    render=LucaVoiceDialogue.render

