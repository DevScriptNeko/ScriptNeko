# SPDX-License-Identifier: GPL-3.0-only
"""Separate bounded form for game credits and two loose INI formats."""
import struct,re
from hashlib import sha256
from collections.abc import Mapping
from scriptneko.sdk import Document, Unit, FormatError
from .slots import SELECTED
BASE=2733928
SIZE=393496
SCFG={'variant':'cosmic-strg-display-v1'}
DECK={'variant':'cosmic-deck-ini-v1'}
SPREAD={'variant':'cosmic-intro-spread-v1'}
BASELINE='cab1442bd23e5ae7e2f97b9fc1b6cfb338702ab5c74d3e1692582a77bd2d370c'
META={DECK['variant']:(r'^(?:name|desc)="([^"\r\n]+)"\r?$',10,'945c46e037277dedfda659a888cb7551a9a36f9a54a958b3b56593034d3509b8'),
      SPREAD['variant']:(r'^(?:name = |reading_\d+ = [A-E]@)([^@\r\n]+)(?:@.*)?\r?$',50,'54dafe6694fb8dac68a18073fb32e3080493e2902fd125d8717515e4c9799b55')}
def check(ok,why):
    if not ok:raise FormatError('display',why)

def text_bytes(value):
    check(type(value)is str and 0<len(value)<=2048 and value.strip() and value.isprintable(),'Expected printable text')
    return value.encode('utf8')

class Display:
    api_version=1
    version='1.0.0'
    format_id='vn_cosmic_wheel:display'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config) in (SCFG,DECK,SPREAD),'Pick a reviewed display format')
    def parse(self,raw,config):
        self.validate_config(config)
        check(type(raw)is bytes and 0<len(raw)<=SIZE,'Invalid display source')
        units=[];bounds=[]
        if dict(config)!=SCFG:
            pattern,count,pin=META[config['variant']]
            try:body=raw.decode('utf8')
            except UnicodeError as e:raise FormatError('encoding','Expected UTF-8 data')from e
            masked=[];pos=0
            for i,match in enumerate(re.finditer(pattern,body,re.M)):
                a,b=match.span(1)
                masked.extend((body[pos:a],'\0'))
                pos=b
                value=match[1]
                text_bytes(value)
                units.append(Unit(f'field-{i:03d}',value,order=i))
                bounds.append((a,b))
            masked.append(body[pos:])
            check(len(units)==count and sha256(''.join(masked).encode()).hexdigest()==pin,'Locked native INI structure changed')
        else:
            check(len(raw)==SIZE and struct.unpack_from('<I',raw)[0]==11589,'Expected native STRG table')
            masked=bytearray(raw)
            for n in SELECTED:
                start,end=struct.unpack_from('<II',raw,4+4*n)
                start-=BASE;end-=BASE
                check(0<=start<end<=len(raw) and 6<=end-start<=128,'Invalid display slot')
                size=struct.unpack_from('<I',raw,start)[0]
                check(0<size<=end-start-5 and not any(raw[start+4+size:end]),'Unexpected string terminator or padding')
                try:text=raw[start+4:start+4+size].decode('utf8')
                except UnicodeError as exc:raise FormatError('encoding','Invalid native UTF-8') from exc
                text_bytes(text)
                masked[start:end]=bytes(end-start)
                key=f'strg-{n:05d}-max{end-start-5}'
                units.append(Unit(key,text,order=len(units)))
                bounds.append((start,end))
            check(sha256(masked).hexdigest()==BASELINE,'Unexpected data outside reviewed STRG slots')
        return Document(self.format_id,raw,tuple(units),tuple(bounds))

    def render(self,document,translations,config):
        check(type(document) is Document and isinstance(translations,Mapping),'Expected display strings')
        doc=self.parse(document.raw,config)
        check(doc==document and set(translations)<={u.key for u in doc.units},'Invalid snapshot or translation key')
        if dict(config)==SCFG:
            out=bytearray(doc.raw)
            for u,(start,end) in zip(doc.units,doc.state):
                value=translations.get(u.key,u.source)
                if value==u.source:continue
                data=text_bytes(value)
                check(len(data)<=end-start-5,f'{u.key} exceeds the {end-start-5}-byte UTF-8 slot')
                out[start:end]=struct.pack('<I',len(data))+data+bytes(end-start-4-len(data))
            out=bytes(out)
        else:
            body=doc.raw.decode('utf8');fragments=[];pos=0
            for u,(a,b) in zip(doc.units,doc.state):
                value=translations.get(u.key,u.source)
                text_bytes(value)
                check(not set(value)&set('";@[]#%|$'),'Unexpected INI delimiter or control')
                fragments.extend((body[pos:a],value));pos=b
            fragments.append(body[pos:])
            out=''.join(fragments).encode('utf8')
        rebuilt=self.parse(out,config)
        check([u.source for u in rebuilt.units]==[translations.get(u.key,u.source)for u in doc.units],'Display text changed on export')
        return rebuilt.raw
