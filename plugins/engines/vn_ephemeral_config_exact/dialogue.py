# SPDX-License-Identifier: GPL-3.0-only
"""Parse and rebuild the exact extended Win32 settings dialog records."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import unpack_from

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_ephemeral_config_exact:extended-dialog-labels'
MAX_FIELD = 160
VARIANT = 'ephemeral-win32-settings-dialog-v1'
LANGS = {10, 1028, 1033}


def require(condition, code='literal', message='Unexpected extended settings dialog'):
    if not condition:
        raise FormatError(code, message)


@dataclass(frozen=True)
class Record:
    piece: bytes
    key: str | None
    text: str
    start: int
    stop: int

    def fixed(self):
        if self.key is None:
            return self.piece
        return (self.piece[:self.start], self.piece[self.stop:])


def settings(config):
    require(isinstance(config, Mapping) and set(config)=={'variant','dialog','language'} and config['variant']==VARIANT
            and config['dialog'] in (100,101,102,103) and config['language'] in LANGS,'config')
    return config['dialog']


def parse(raw, page):
    require(type(raw) is bytes and 40<=len(raw)<=1536)
    mark = 26
    version,signature,_,_,style,count,*_=unpack_from('<HHIIIHhhhh',raw)
    require((version,signature,count)==(1,65535,{100:2,101:8,102:26,103:30}[page]))

    def word():
        nonlocal mark
        require(mark+2<=len(raw))
        value,=unpack_from('<H',raw,mark)
        mark+=2
        return value

    def field():
        start=mark
        code=word()
        if code==65535:
            return word(),start,mark
        while code:
            code=word()
        try:
            return raw[start:mark-2].decode('utf-16le'),start,mark-2
        except UnicodeDecodeError as error:
            raise FormatError('literal','Invalid UTF-16 in a settings field') from error

    require(field()[0]==field()[0]=='')
    caption,start,end=field()
    require(isinstance(caption,str) and bool(caption))
    if style&64:
        mark+=6
        require(isinstance(field()[0],str))
    records=[Record(raw[:mark],'title',caption,start,end)]
    for ordinal in range(count):
        aligned=(mark+3)&~3
        require(not any(raw[mark:aligned]) and aligned+24<=len(raw))
        mark=aligned
        base=mark
        _,_,flags,*_,identity=unpack_from('<IIIhhhhI',raw,mark)
        mark+=24
        kind,_,_=field()
        caption,start,end=field()
        extra=word()
        mark+=extra
        require(mark<=len(raw))
        literal = kind in (0x80,0x82) and isinstance(caption,str) and caption and not (kind==0x82 and flags&31 in (3,14))
        pinned = (page==101 and identity in (1000,1001,1002)) or (page in (102,103) and ordinal in (5,6,7,8))
        records.append(Record(raw[base:mark],f'control-{ordinal:02d}' if literal and not pinned else None,
                              caption if isinstance(caption,str) else '',start-base,end-base))
    require(not any(raw[mark:]),'bounds','Unexpected bytes beyond the last settings control')
    return tuple(records)


def protected(records):
    return tuple((row.key,row.fixed()) for row in records)


def rebuild(raw, page, translations):
    records = parse(raw,page)
    target = bytearray()
    for number,row in enumerate(records):
        if number:
            target.extend(bytes(-len(target)%4))
        if row.key not in translations:
            target.extend(row.piece)
            continue
        chosen = translations[row.key]
        require(isinstance(chosen,str) and chosen and chosen.isprintable() and '\uffff' not in chosen
                and chosen.count('&')==row.text.count('&'),'literal','Keep a printable settings caption and its accelerator marks')
        require(all(chosen.count(token)==row.text.count(token) for token in ('%s','%d','%u','%i','%%')),
                'literal','The caption must keep its original formatting placeholders')
        try:
            encoded = chosen.encode('utf-16le')
        except UnicodeError as error:
            raise FormatError('literal','Invalid UTF-16 settings caption') from error
        require(len(encoded)<=MAX_FIELD*2,'limit','Settings caption exceeds 160 UTF-16 units')
        target.extend(row.piece[:row.start]+encoded+row.piece[row.stop:])
    require(len(target)<=len(raw),'limit','The settings captions exceed the combined original dialog resource capacity')
    revised=bytes(target)+bytes(len(raw)-len(target))
    fresh=parse(revised,page)
    require(protected(fresh)==protected(records),'verify','A locked settings control or layout field changed')
    return revised


class ConfigDialogue:
    format_id=FORMAT
    api_version=1
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        settings(config)

    def parse(self,raw,config):
        choices = parse(raw,settings(config))
        return Document(FORMAT,raw,tuple(Unit(row.key,row.text) for row in choices if row.key),choices)

    def render(self,document,translations,config):
        original=self.parse(document.raw,config)
        require(document==original and isinstance(translations,Mapping)
                and set(translations)<=set(unit.key for unit in original.units),'snapshot')
        if not translations:
            return document.raw
        return rebuild(document.raw,settings(config),translations)
