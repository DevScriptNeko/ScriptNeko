"""Isolated fixed-native-control candidate; never changes the legacy codec.

SPDX-License-Identifier: GPL-3.0-only

The current Edo native renderer compares IT with strncmp(..., 2), and n as
one byte. Alphabetic prose after those controls remains editable prose.
No separator is inserted. Source actor assignments remain unknown until qualified independently.
"""
from collections.abc import Mapping
import re

from scriptneko.sdk import Document, Unit
from .native_stcm import (HakuokiDialogue, instructions, call_targets,
    literal_argument, NAME, text_value, native_literal, INS, U32, MAX_BYTES, fail)

ID='vn_hakuoki_fixed_controls:dialogue'
VARIANT='hakuoki-stcm2l-fixed-native-controls-v2'
CONTROL=re.compile(r'@|#IT|#n|#Name\[[0-9]+\]|#Color\[[^\[\]\r\n]{0,120}\]')


def segments(value):
    start=0
    for marker in CONTROL.finditer(value):
        yield start,marker.start()
        start=marker.end()
    yield start,len(value)


def validate_source(value):
    if '#' in CONTROL.sub('',value):
        fail('control','Unknown source hash syntax outside the qualified fixed native controls')


class FixedControlDialogue(HakuokiDialogue):
    format_id=ID
    version='2.0.0'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            fail('config','Select the explicit fixed-native-control Hakuoki candidate')

    def parse(self,raw,config):
        self.validate_config(config)
        rows=instructions(raw)
        targets=call_targets(raw,rows)
        units,states,speaker=[],[],None
        for row in rows:
            if not row.call:
                if row.opcode in (0,3,6,500):
                    speaker=None
                continue
            kind=targets.get(row.opcode)
            if kind not in (101,201):
                continue
            value=literal_argument(raw,row)
            if kind==201:
                speaker=None  # No unqualified legacy last-name assignments in the additive public candidate.
                continue
            if value is None:
                continue
            validate_source(value)
            ranges=[]
            for ordinal,(a,b) in enumerate(segments(value)):
                segment=value[a:b]
                text=segment.strip()
                if not text_value(text):
                    continue
                start=a+len(segment)-len(segment.lstrip())
                key=f'line-{row.offset:07d}-{ordinal}'
                units.append(Unit(key,text,speaker=speaker,order=len(units)))
                ranges.append((key,start,start+len(text)))
            if ranges:
                states.append((row.offset+INS.size,value,tuple(ranges)))
        return Document(ID,raw,tuple(units),tuple(states))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('contract','Expected the inspected fixed-control Hakuoki document')
        before=self.parse(document.raw,config)
        if before!=document:
            fail('snapshot','Fixed-control document differs from source projection')
        expected={u.key:u.source for u in before.units}
        changes={}
        for key,value in translations.items():
            if (type(key) is not str or key not in expected or key in changes
                    or not text_value(value) or '#' in value or '@' in value
                    or '\\n' in value or value!=value.strip()):
                fail('literal','Replacement must be plain text without native controls')
            if expected[key]!=value:
                changes[key]=value
                expected[key]=value
        if not changes:
            return before.raw
        out=bytearray(before.raw)
        out.extend(bytes(-len(out)%4))
        for reference,value,ranges in before.state:
            if not any(key in changes for key,_,_ in ranges):
                continue
            original_controls=CONTROL.findall(value)
            for key,start,end in reversed(ranges):
                if key in changes:
                    value=value[:start]+changes[key]+value[end:]
            if CONTROL.findall(value)!=original_controls:
                fail('control','Native fixed control tokens changed during replacement')
            U32.pack_into(out,reference,len(out))
            out.extend(native_literal(value))
            if len(out)>MAX_BYTES:
                fail('limit','Replacement exceeds the qualified script budget')
        result=bytes(out)
        after=self.parse(result,config)
        if [(u.key,u.source,u.speaker) for u in after.units]!=[
                (u.key,expected[u.key],u.speaker) for u in before.units]:
            fail('projection','Fixed-control text or source actor identities changed')
        return result
