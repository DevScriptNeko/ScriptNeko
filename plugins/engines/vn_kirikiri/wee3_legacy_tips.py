# SPDX-License-Identifier: GPL-3.0-only
"""Read and replace literal prose in the original WEE3 Tips table.

The source is a TJS expression. Match its fixed data schema without evaluating
it. For literal escaping see the Kirikiri Z TJS2 token documentation.
"""
from collections.abc import Mapping
import json
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import wee3_menu, wee3_music


ID='vn_kirikiri:wee3-legacy-tips'
CONFIG={'variant':'wee3-tjs-tips-literals-v1'}
LITERAL=r'"(?:[^"\\\r\n]|\\["\\])*"'
H=r'[ \t]*'
NL=r'[ \t]*\r\n'
ROW=re.compile(
    rf'{H}"(?P<id>[0-9]{{2}}-[0-9]{{2}})"{H}=>{H}%\[{NL}'
    rf'{H}"no"{H}=>{H}(?P<number>[0-9]+),{NL}'
    rf'{H}"seq"{H}=>{H}(?P<sequence>[0-9]+),{NL}'
    rf'{H}"category"{H}=>{H}(?P<category>{LITERAL}),{NL}'
    rf'{H}"name"{H}=>{H}(?P<name>{LITERAL}),{NL}'
    rf'{H}"img"{H}=>{H}{LITERAL},{NL}'
    rf'{H}"flg"{H}=>{H}(?:true|false),{NL}'
    rf'{H}"data"{H}=>{H}\[{NL}'
    rf'(?P<data>(?:{H}{LITERAL},{NL})+)'
    rf'{H}\]{NL}{H}\],{NL}'
)
PARAGRAPH=re.compile(rf'{H}(?P<value>{LITERAL}),{NL}')


class LegacyWee3Tips:
    api_version=1
    format_id=ID
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config) not in (CONFIG, wee3_menu.CONFIG, wee3_music.CONFIG):
            raise FormatError('config','Select the exact WEE3 legacy Tips source variant')

    def parse(self,raw,config):
        self.validate_config(config)
        if dict(config) == wee3_menu.CONFIG:
            return wee3_menu.parse(raw, ID)
        if dict(config) == wee3_music.CONFIG:
            return wee3_music.parse(raw, ID)
        if type(raw) is not bytes or not raw.startswith(b'\xff\xfe') or len(raw)>128*1024:
            raise FormatError('variant','Expected a bounded UTF-16LE WEE3 Tips document')
        try:
            source=raw[2:].decode('utf-16-le')
        except UnicodeError as exc:
            raise FormatError('encoding','Invalid WEE3 UTF-16LE Tips source') from exc
        if not source.startswith('%[\r\n') or not source.endswith(']\r\n'):
            raise FormatError('structure','Unexpected WEE3 Tips expression boundaries')
        begin=4
        rows=[]
        units=[]
        spans=[]
        names=set()
        while begin<len(source)-3:
            row=ROW.match(source,begin)
            if row is None:
                raise FormatError('structure','Unexpected WEE3 Tips entry schema')
            begin=row.end()
            identity=row['id']
            expected=f'{int(row["number"]):02d}-{int(row["sequence"]):02d}'
            if identity!=expected or identity in rows:
                raise FormatError('identity','WEE3 Tips requires matching, unique entry keys')
            rows.append(identity)
            fields=[(f'{identity}-{key}',*row.span(key)) for key in ('category','name')]
            left,right=row.span('data')
            fields.extend((f'{identity}-paragraph-{number}',*value.span('value'))
                          for number,value in enumerate(PARAGRAPH.finditer(source,left,right),1))
            for key,start,end in fields:
                try:
                    text=json.loads(source[start:end])
                except ValueError as exc:
                    raise FormatError('literal','Unrecognized native WEE3 Tips literal') from exc
                if key.endswith('-name'):
                    if text in names:
                        raise FormatError('identity','WEE3 Tips titles must remain unique')
                    names.add(text)
                if text.strip():
                    units.append(Unit(key,text,order=len(units)))
                    spans.append((key,start,end))
        if begin!=len(source)-3 or len(rows)!=44:
            raise FormatError('structure','Expected the observed 44 native Tips entries')
        return Document(ID,raw,tuple(units),(tuple(spans),tuple(rows)))

    def render(self,document,translations,config):
        self.validate_config(config)
        if dict(config) == wee3_menu.CONFIG:
            return wee3_menu.render(document, translations, ID)
        if dict(config) == wee3_music.CONFIG:
            return wee3_music.render(document, translations, ID)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('contract','Expected a WEE3 Tips source document and text mapping')
        canonical=self.parse(document.raw,config)
        if canonical!=document or canonical.state!=document.state:
            raise FormatError('snapshot','Original WEE3 Tips projection changed')
        spans,rows=canonical.state
        units={unit.key:unit.source for unit in canonical.units}
        if set(translations)-set(units):
            raise FormatError('key','Unknown WEE3 Tips text field')
        source=document.raw[2:].decode('utf-16-le')
        for key,start,end in reversed(spans):
            if key not in translations or translations[key]==units[key]:
                continue
            value=translations[key]
            if (type(value) is not str or not value.strip() or len(value)>4096
                    or any(not character.isprintable() for character in value)):
                raise FormatError('literal','Use one line of printable text for each WEE3 Tips field')
            source=source[:start]+json.dumps(value,ensure_ascii=False)+source[end:]
        result=b'\xff\xfe'+source.encode('utf-16-le')
        fresh=self.parse(result,config)
        if fresh.state[1]!=rows or dict((field.key,field.source) for field in fresh.units)!=units|dict(translations):
            raise FormatError('verification','WEE3 Tips organization or literal values changed')
        return result
