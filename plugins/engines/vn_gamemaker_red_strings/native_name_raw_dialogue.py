# SPDX-License-Identifier: GPL-3.0-only
"""Separate raw-dialogue metadata for exact reviewed native NF references."""
from dataclasses import replace
from scriptneko.sdk import Document
from .native_dialogue_choices import RawDialogueChoices,loader_view
from .preformat_literals import TOKEN,RESERVED
from .native_name_protected_table import NFS


class NativeNameRawDialogue(RawDialogueChoices):
    format_id='vn_gamemaker_red_strings:raw-name-control-speakers'
    variant='red-strings-native-raw23NF-source-speakers-v1'

    def parse(self,raw,config):
        doc=super().parse(raw,config);native,offsets=loader_view(doc.state.text,True)
        events=[]
        for token in TOKEN.finditer(native):
            value=token.group()
            if value.startswith('[VAR:'):
                key=value[5:-1]
                # A reviewed macro is an explicit source identifier. Unknown
                # macro bodies may affect NAME state, so clear rather than guess.
                events.append((offsets[token.end()-1]+1,key.removeprefix('NF_') if key in NFS else None))
            elif value.startswith('[NAME:'):
                name=value[6:-1]
                events.append((offsets[token.end()-1]+1,name if name and len(name)<=256 and not any(c in RESERVED for c in name) else None))
            elif value in ('[CLEAR]','[CONTINUE]','[END]'):
                events.append((offsets[token.end()-1]+1,None))
        units=[];event=0;actor=None
        for unit,spans in zip(doc.units,doc.state.groups,strict=True):
            first=spans[0][0]
            while event<len(events) and events[event][0]<=first:actor=events[event][1];event+=1
            units.append(replace(unit,speaker=None if unit.key.startswith('choice-') else actor))
        return Document(self.format_id,raw,tuple(units),doc.state,doc.diagnostics)
