# SPDX-License-Identifier: GPL-3.0-only
"""Isolated exact-scope Ever17 English MES format candidate."""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import pack_into

from scriptneko.sdk import Document, FormatError, Unit

from .english_codebook import TEXT_MAP, display_name
from .mes_inventory import SENTINEL, pin, scan


CONFIG={'variant':'ever17-18121027-mes-english-preserved-v1'}
FORMAT='resource_ever17_local:english-mes'
GLYPH_LIMIT=656
MAX_MEMBER=1024**2
REVERSE={value:key for key,value in TEXT_MAP.items()}
KEEP=re.compile(r'⟦MES:([0-9A-F]{4})⟧')
assert len(REVERSE)==len(TEXT_MAP)


@dataclass(frozen=True)
class Snapshot:
    digest:str


def fail(code):
    raise FormatError(code,'Unsupported or inconsistent Ever17 English MES text')


def encode(code):
    return (0x8000+code).to_bytes(2,'big')


def preview(codes, mapping=TEXT_MAP):
    return ''.join(mapping.get(code,f'⟦MES:{code:04X}⟧') for code in codes)


def native(text,expected_held,reverse=REVERSE):
    if not isinstance(text,str) or not text or len(text)>16000:
        fail('target_length')
    matches=tuple(KEEP.finditer(text))
    if tuple(int(m.group(1),16) for m in matches)!=expected_held:
        fail('native_glyph_placeholder_changed')
    parts=[]
    cursor=0
    for m in matches:
        parts.append(plain_text(text[cursor:m.start()],reverse))
        parts.append(encode(int(m.group(1),16)))
        cursor=m.end()
    parts.append(plain_text(text[cursor:],reverse))
    return b''.join(parts)


def plain_text(text,reverse=REVERSE):
    try:
        return b''.join(encode(reverse[c]) for c in text)
    except KeyError:
        fail('glyph_not_available')


def inventory(raw,cancel,mapping=TEXT_MAP):
    try:
        rows,records=scan(raw)
    except (AssertionError,ValueError):
        fail('invalid_mes')
    units=[]
    spans={}
    for record in records:
        cancel()
        name=record.name_codes()
        speaker=display_name(name)
        named=bool(record.tokens) and record.tokens[0][0]==1
        modes=tuple(op for op,_ in record.tokens if op in (1,2))
        if (modes!=((1,2) if named else ()) or (name and not speaker)):
            fail('unsupported_native_speaker')
        position=record.position
        current=[]
        run_start=position
        control_count=0
        channel='name' if named else 'text'
        for op,value in (*record.tokens,(255,b'')):
            if op is None:
                if not 0<=value<GLYPH_LIMIT:
                    fail('glyph_index_out_of_bounds')
                if not current:
                    run_start=position
                current.append(value)
                position+=2
                continue
            if current and channel=='text':
                key=f'mes:{record.row_id}:{control_count}'
                unit=Unit(key,preview(current,mapping),speaker=speaker,order=len(units))
                units.append(unit)
                spans[key]=(record.row_id,run_start,position,tuple(g for g in current if g not in mapping))
            if op==2:
                channel='text'
            control_count+=1
            current.clear()
            position+=1+len(value)
        if position!=record.stop:
            fail('record_extent')
    return rows,records,tuple(units),spans


class Ever17EnglishMes:
    api_version=1
    format_id=FORMAT
    version='1.0.0'
    config=CONFIG
    text_map=TEXT_MAP
    reverse_map=REVERSE

    def __init__(self,cancellation=None):
        self.check=cancellation.check if cancellation else lambda:None

    def validate_config(self,config):
        if not isinstance(config,Mapping) or config!=self.config:
            fail('explicit_ever17_locale_config_required')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>MAX_MEMBER:
            fail('member_limit')
        _,_,units,_=inventory(raw,self.check,self.text_map)
        return Document(self.format_id,raw,units,Snapshot(pin(raw)))

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or type(document.raw) is not bytes or len(document.raw)>MAX_MEMBER:
            fail('snapshot')
        raw=document.raw
        rows,records,units,spans=inventory(raw,self.check,self.text_map)
        expected=Document(self.format_id,raw,units,Snapshot(pin(raw)))
        if expected!=document or expected.state!=document.state or not isinstance(translations,Mapping):
            fail('snapshot')
        if len(translations)>len(units):
            fail('targets_limit')
        if any(key not in spans for key in translations):
            fail('unknown_key')
        targets=dict(translations)
        changes=defaultdict(list)
        for unit in units:
            self.check()
            target=targets.get(unit.key,unit.source)
            if target!=unit.source:
                row,start,end,held=spans[unit.key]
                changes[row].append((start,end,native(target,held,self.reverse_map)))
        if not changes:
            return raw
        start=16+len(rows)*8
        rebuilt=bytearray(raw[:start])
        relocations={}
        for record in records:
            self.check()
            relocations[record.row_id]=len(rebuilt)-start
            cursor=record.position
            for begin,end,data in changes.get(record.row_id,()):
                rebuilt.extend(raw[cursor:begin])
                rebuilt.extend(data)
                cursor=end
            rebuilt.extend(raw[cursor:record.stop])
            if len(rebuilt)>MAX_MEMBER:
                fail('rebuilt_member_limit')
        for i,(key,pos) in enumerate(rows):
            if pos!=SENTINEL:
                pack_into('<I',rebuilt,20+i*8,relocations[key])
        result=bytes(rebuilt)
        _,_,new_units,_=inventory(result,self.check,self.text_map)
        intended=tuple((u.key,targets.get(u.key,u.source),u.speaker) for u in units)
        if intended!=tuple((u.key,u.source,u.speaker) for u in new_units):
            fail('fresh_native_verification')
        return result
