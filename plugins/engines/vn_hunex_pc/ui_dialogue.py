# SPDX-License-Identifier: GPL-3.0-only
"""Native HESE UI string tables, projected with the original CSB glyph bank.

The installed getter returns native_base + header[8] + table[64 + index*4].
Only those glyph strings are editable. Instructions and original pools stay
byte-identical; changed strings append and only their table cells relocate.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from,pack_into,pack
import unicodedata
from scriptneko.sdk import Document,Unit,FormatError
from .dialogue import split,MAX_SCRIPT,MAX_MESSAGE_WORDS

FORMAT='vn_hunex_pc:hese-ui-tables'
VARIANT='hese-pc-native-ui-glyph-table-v1'


def fail(code,message):raise FormatError(code,message)


def plain(value):
    return(type(value)is str and bool(value)and value==value.strip()
        and all(not unicodedata.category(c).startswith('C')for c in value))


@dataclass(frozen=True)
class Entry:
    ordinal:int
    offset:int
    end:int
    tokens:tuple
    spans:tuple


@dataclass(frozen=True)
class State:
    digest:bytes
    base:int
    entries:tuple


class HeseUiTables:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping)or dict(config)!={'variant':VARIANT}:
            fail('config','Select the native HESE UI table format')

    def parse(self,raw,config):
        self.validate_config(config)
        prefix,native,glyph_map=split(raw)
        if(not 64<=len(native)<=MAX_SCRIPT or len(native)%32
            or native[:8]!=b'HESE\0\0\1\0' or any(native[16:64])):
            fail('variant','Unknown native HESE UI header')
        base,count=unpack_from('<II',native,8)
        if(not 1<=count<=4096 or base!=(64+4*count+31)&~31
            or base>=len(native)or any(native[64+4*count:base])):
            fail('bounds','Unknown native HESE UI table extent')
        offsets=unpack_from('<'+str(count)+'I',native,64)
        units,entries,intervals=[],[],[]
        for ordinal,offset in enumerate(offsets):
            start=base+offset
            if offset%2 or not base<=start<len(native)-1:
                fail('bounds','UI string points outside its native body')
            at=start;words=[]
            while at+2<=len(native)and len(words)<MAX_MESSAGE_WORDS:
                value=unpack_from('<H',native,at)[0];at+=2
                if value==0:break
                if value!=0x2c and not 0x8000<=value<0x8000+len(glyph_map):
                    fail('variant','Unknown native control in a UI string')
                words.append(value)
            else:fail('bounds','UI string has no bounded native terminator')
            intervals.append((start,at));spans=[];left=0;run=0
            for stop in[*[i for i,v in enumerate(words)if v==0x2c],len(words)]:
                text=''.join(glyph_map[v-0x8000]for v in words[left:stop])
                trimmed=text.strip()
                if trimmed:
                    if not plain(trimmed):fail('variant','Unknown UI glyph scalar')
                    first=left+len(text)-len(text.lstrip());last=first+len(trimmed)
                    key=f'ui-{ordinal:04d}-run-{run:03d}'
                    units.append(Unit(key,trimmed,order=len(units)));spans.append((key,first,last));run+=1
                left=stop+1
            entries.append(Entry(ordinal,offset,at,tuple(words),tuple(spans)))
        ordered=sorted(set(intervals))
        if any(a[1]>b[0]and a[1]!=b[1]for a,b in zip(ordered,ordered[1:])):
            fail('bounds','Native UI strings overlap without a shared terminator')
        return Document(FORMAT,raw,tuple(units),State(sha256(raw).digest(),base,tuple(entries)))

    def render(self,document,translations,config):
        if type(document)is not Document or not isinstance(translations,Mapping):
            fail('snapshot','Expected a native UI document and target mapping')
        current=self.parse(document.raw,config)
        if(document!=current or type(document.state)is not State or document.state!=current.state):
            fail('snapshot','Native UI snapshot changed')
        expected={u.key:u.source for u in current.units};captured={}
        if len(translations)>len(expected):fail('targets','Too many native UI targets')
        try:
            for key,value in translations.items():
                if type(key)is not str or key not in expected or key in captured or not plain(value):
                    fail('targets','Unknown native UI key or unsafe literal')
                captured[key]=value
            if dict(translations)!=captured:fail('conflict','UI target mapping changed')
        except(RuntimeError,KeyError,TypeError)as error:
            raise FormatError('conflict','UI target mapping changed')from error
        changed={k:v for k,v in captured.items()if expected[k]!=v}
        if not changed:return current.raw
        prefix,native,glyph_map=split(current.raw);alphabet={v:0x8000+i for i,v in enumerate(glyph_map)}
        output=bytearray(native)
        for entry in current.state.entries:
            if not any(k in changed for k,_,_ in entry.spans):continue
            tokens=list(entry.tokens)
            for key,start,end in reversed(entry.spans):
                if key not in changed:continue
                try:tokens[start:end]=[alphabet[c]for c in changed[key]]
                except KeyError as error:raise FormatError('encoding','Native source font lacks a requested UI glyph')from error
            if len(tokens)>=MAX_MESSAGE_WORDS:fail('limit','Native UI target exceeds its word budget')
            offset=len(output)-current.state.base
            payload=b''.join(pack('<H',v)for v in[*tokens,0])
            if len(output)+len(payload)>MAX_SCRIPT-31:fail('limit','Native UI body exceeds its bound')
            pack_into('<I',output,64+4*entry.ordinal,offset);output.extend(payload)
        output.extend(bytes(-len(output)%32));result=prefix+bytes(output)
        fresh=self.parse(result,config);expected.update(changed)
        if [(u.key,u.source,u.speaker)for u in fresh.units]!=[(u.key,expected[u.key],u.speaker)for u in current.units]:
            fail('projection','Native UI target identities changed')
        return result
