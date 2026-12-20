# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-size nested UTF-16 tables in AGAR.

Keep original byte budgets, offset arrays, control tokens, and every blank slot.
The twilight variant requires only the final 60-byte PAK, not its graphics.
"""
from collections.abc import Mapping
from dataclasses import replace
import re
import struct
from scriptneko.sdk import Document, Unit, FormatError


TOKENS = re.compile(r'%(?:HLP|CTRL)_[A-Z0-9_]+%|\\.|\n|[<>%#\[\]{}$\\@◇]')
HEADER = b'\xff\xfe'


def require(ok,where=''):
    if not ok:
        raise FormatError('layout','Unsupported AGAR bin text, command change or slot overflow',where)


def ranges(raw,start,end,n,inner):
    length=4*(1+n+int(inner))
    require(0<=start<end<=len(raw) and end-start>=length)
    count,*offsets=struct.unpack_from('<%dI'%(1+n+int(inner)),raw,start)
    require(count==n)
    first=length if inner else (length+15)//16*16
    require(offsets[0]==first and not any(raw[start+length:start+first]))
    if inner:
        require(0<=end-start-offsets[-1]<16 and not any(raw[start+offsets[-1]:end]))
    else:
        offsets.append(end-start)
    for a,b in zip(offsets,offsets[1:]):
        require(a%4==0 and b%4==0 and first<=a<b<=end-start and b-a>=4)
        if not inner:
            require(a%16==0)
        yield start+a,start+b


def valid(value):
    return type(value) is str and all(c=='\n' or c.isprintable() for c in value)


class BinText:
    api_version=1
    version='1.0.0'

    def validate_config(self,config):
        require(isinstance(config,Mapping) and set(config)=={'variant','table'}
                and config['variant']==self.variant and type(config['table']) is str and config['table'] in self.sizes)

    def parse(self,raw,config):
        self.validate_config(config)
        table=config['table']
        size,counts=self.sizes[table]
        require(type(raw) is bytes and len(raw)==size)
        groups=[(0,size)] if table=='twilight' else ranges(raw,0,size,len(counts),False)
        units,spans=[],[]
        for group,((start,end),n) in enumerate(zip(groups,counts,strict=True)):
            for pos,(a,b) in enumerate(ranges(raw,start,end,n,True)):
                require(raw[a:a+2]==HEADER and raw[b-2:b]==b'\0\0')
                try:
                    value=raw[a+2:b].decode('utf-16le').rstrip('\0')
                except UnicodeError as exc:
                    raise FormatError('encoding','Malformed US bin text') from exc
                require(valid(value))
                if not value.strip():
                    continue
                key=f'bin-{table}-{group:02d}-{pos:04d}'
                units.append(Unit(key,value,order=len(units)))
                spans.append((a+2,b))
        return Document(self.format_id,raw,tuple(units),tuple(spans))

    def render(self,document,translations,config):
        require(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        require(base==document and base.state==document.state)
        updates=dict(translations)
        require(updates.keys()<={u.key for u in base.units})
        result=bytearray(base.raw)
        expected=[]
        for u,(a,b) in zip(base.units,base.state,strict=True):
            new=updates.get(u.key,u.source)
            require(type(new) is str and 0<len(new)<=(b-a-2)//2 and new.strip() and valid(new),u.key)
            require(TOKENS.findall(new)==TOKENS.findall(u.source),u.key)
            expected.append(replace(u,source=new))
            if new==u.source:
                continue
            encoded=new.encode('utf-16le')
            require(len(encoded)<=b-a-2,u.key)
            result[a:b]=encoded.ljust(b-a,b'\0')
        rebuilt=bytes(result)
        check=self.parse(rebuilt,config)
        require(check.state==base.state and check.units==tuple(expected))
        return rebuilt
