# SPDX-License-Identifier: GPL-3.0-only
"""Explicit English lyric records and English song metadata."""
from collections.abc import Mapping
from scriptneko.sdk import Document,Unit,FormatError
import re
LYRICS={'variant':'symphonic-en-lyrics'}
INFO={'variant':'symphonic-en-song-info'}

def check(ok,why):
    if not ok:raise FormatError('song',why)

class Song:
    api_version=1
    version='1.0.0'
    format_id='vn_hypack_local:song'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config) in (LYRICS,INFO),'Select an English song table')
    def parse(self,raw,config):
        self.validate_config(config)
        check(type(raw)is bytes and 0<len(raw)<=1024**2,'Invalid song table size')
        try:body=raw.decode('utf8')
        except UnicodeError as e:raise FormatError('encoding','Expected a UTF-8 table')from e
        spans=[];units=[]
        if dict(config)==LYRICS:
            for m in re.finditer(r'(?m)^\d+,\d+(?:\.\d+)?,@EN,([^\r\n]+),\r?$',body):
                spans.append(m.span(1))
            check(len(spans)==body.count(',@EN,') and len(spans)>0,'Unreviewed lyric record')
            kind='caption'
        else:
            section=re.search(r'(?m)^\[EN\]\r?\n([^\[]+)(?=^\[ZH\])',body)
            check(section and body.count('[EN]')==1,'Missing English metadata')
            spans=[(section.start(1)+m.start(),section.start(1)+m.end())
                   for m in re.finditer(r'[^\r\n]+',section[1])]
            check(len(spans) in (5,6),'Unexpected metadata layout')
            kind='credit'
        for i,(a,b) in enumerate(spans):
            check(body[a:b].isprintable(),'Unexpected text control')
            units.append(Unit(f'{kind}-{i:03d}',body[a:b],order=i))
        return Document(self.format_id,raw,tuple(units),tuple(spans))
    def render(self,document,translations,config):
        check(type(document)is Document and isinstance(translations,Mapping),'Invalid song document')
        doc=self.parse(document.raw,config)
        check(doc==document and doc.state==document.state and set(translations)<={u.key for u in doc.units},'Invalid field or snapshot')
        original=doc.raw.decode('utf8')
        pieces=[];p=0;values=[]
        for unit,(a,b) in zip(doc.units,doc.state):
            value=translations.get(unit.key,unit.source)
            if value!=unit.source:
                check(type(value)is str and 0<len(value)<=4096 and value.strip() and value.isprintable()
                      and not any(c in value for c in '[]@\\'),'Keep native control syntax')
            values.append(value)
            pieces.extend([original[p:a],value])
            p=b
        pieces.append(original[p:])
        data=''.join(pieces).encode('utf8')
        check([u.source for u in self.parse(data,config).units]==values,'A song field changed on re-read')
        return data
