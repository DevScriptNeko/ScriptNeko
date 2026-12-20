# SPDX-License-Identifier: GPL-3.0-only
"""Editable captions in an exact Chrono actor-macro dispatch table."""

import codecs
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit


FORMAT='vn_chrono_name_labels:fixed-captions'
VARIANT='chrono-exact-macro-display-captions-v1'
MACROS=frozenset(('ibuki','yoruno','inndou','toyama','takei','asakura','koitsumi','sakura','ibuki？','mobu'))
LITERAL=re.compile(r'(?m)^\[macro name="?([^ \t\r\n"\]]+)"?\][ \t]*\r?\n'
    r'(?:[ \t]*\r?\n)*\[npc \* id="([^"\r\n]+)"\][ \t]*\r?$')
DIGEST=re.compile(r'[a-f0-9]{64}')


@dataclass(frozen=True)
class State:
    text: str
    fields: tuple[tuple[str,int,int], ...]


def fail(code,message):
    raise FormatError(code,message)


def fingerprint(text):
    return sha256(text.encode('utf-8')).hexdigest()


def fields(text):
    selected=[]
    for match in LITERAL.finditer(text):
        if match[1] in MACROS:
            selected.append(('ui-npc-caption-'+match[1],*match.span(2)))
    if {key.removeprefix('ui-npc-caption-') for key,_,_ in selected}!=MACROS or len(selected)!=len(MACROS):
        fail('chrono_name_captions','No exact fixed caption table matches the selected recipe')
    return tuple(selected)


def shape(text,selected):
    parts=[]
    cursor=0
    for key,start,end in selected:
        parts.extend((text[cursor:start],key))
        cursor=end
    parts.append(text[cursor:])
    return fingerprint('\x00'.join(parts))


class ChronoNameCaptions:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or set(config)!={'variant','shape_sha256','reserved_labels_sha256'}:
            fail('config','Select the exact Chrono name-caption dispatch table')
        reserved=config['reserved_labels_sha256']
        if (config['variant']!=VARIANT or not isinstance(config['shape_sha256'],str)
                or not DIGEST.fullmatch(config['shape_sha256']) or not isinstance(reserved,(tuple,list))
                or len(reserved)!=15 or any(not isinstance(pin,str) or not DIGEST.fullmatch(pin) for pin in reserved)
                or len(set(reserved))!=len(reserved)):
            fail('config','The exact caption shape and color-table witness are required')

    def parse(self,raw,config):
        self.validate_config(config)
        if not isinstance(raw,bytes) or not raw.startswith(codecs.BOM_UTF16_LE) or len(raw)>1024*1024:
            fail('encoding','The fixed caption table must be UTF-16LE')
        try:
            text=raw[2:].decode('utf-16-le')
        except UnicodeDecodeError as error:
            raise FormatError('encoding','Invalid UTF-16LE name-caption table') from error
        selected=fields(text)
        if shape(text,selected)!=config['shape_sha256']:
            fail('chrono_name_captions','The native speaker dispatch shape differs from the exact profile')
        units=[]
        for i,(key,start,end) in enumerate(selected):
            source=text[start:end]
            self.check_label(source,config)
            units.append(Unit(key=key,source=source,order=i))
        return Document(self.format_id,raw,tuple(units),State(text,selected))

    @staticmethod
    def check_label(value,config):
        if (not isinstance(value,str) or not value or value!=value.strip() or len(value)>64
                or value.startswith(('&','%')) or any(char in value for char in '[]"`')
                or any(unicodedata.category(char).startswith('C') for char in value)
                or fingerprint(value) in config['reserved_labels_sha256']):
            fail('chrono_name_caption_literal','Enter a plain caption that keeps the stock actor color and dispatch')

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('snapshot','Use the fixed caption table returned by the reader')
        checked=self.parse(document.raw,config)
        if document!=checked or document.state!=checked.state:
            fail('snapshot','The caption snapshot differs from its source bytes')
        targets=dict(translations)
        original={unit.key:unit.source for unit in checked.units}
        if not targets.keys()<=original.keys():
            fail('chrono_name_caption_literal','A selected caption is absent from the source table')
        updated=dict(original)
        for key,value in targets.items():
            self.check_label(value,config)
            updated[key]=value
        if not targets or updated==original:
            return checked.raw
        text=checked.state.text
        for key,start,end in reversed(checked.state.fields):
            text=text[:start]+updated[key]+text[end:]
        output=codecs.BOM_UTF16_LE+text.encode('utf-16-le')
        reopened=self.parse(output,config)
        if {unit.key:unit.source for unit in reopened.units}!=updated:
            fail('chrono_name_captions','The caption edit changed the dispatch shape')
        return output
