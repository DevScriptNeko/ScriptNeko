# SPDX-License-Identifier: GPL-3.0-only
"""Statically witnessed Japanese literals for the unprotected Steam scenario."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import json
import re
from scriptneko.sdk import Document, Unit, FormatError
from . import seven_days_japanese_choice_cohort as cohort
from .seven_days import literal, SPEAKER, CONDITION
from .seven_days_guarded_lines import available_guard_lines
from .seven_days_japanese_paired_display import SevenDaysJapanesePairedDisplay
from .scenario import MAX_BYTES, MAX_UNITS

FORMAT='vn_kirikiri:seven-days-ja-static-literals'
PACKAGE='vn_kirikiri:seven-days-ja-static-package'
SUFFIX='-ja-static-'
MATERIAL=json.loads(Path(__file__).with_name('seven_days_static_shapes.json').read_bytes())
BASES={**cohort.BASES,cohort.FORMAT:cohort.JapaneseChoiceCohort,
       SevenDaysJapanesePairedDisplay.format_id:SevenDaysJapanesePairedDisplay}
TOKEN=re.compile(r'\[(?P<name>[a-zA-Z][a-zA-Z0-9_]*)(?:[ \t][^\[\]\r\n]*)?\]')
TAGS={'c','r','bg','emb','if','eval','else','endif','msg','hidemsg','clearsg','ps'}
SPACE=' \t\u3000'

def invalid():
    raise FormatError('syntax','Changed Seven Days language block or protected control')

def cells(lines,opener,separator,last):
    if (not 0<=opener<separator<last<len(lines) or last-opener>10
            or lines[opener].strip()!=CONDITION or lines[separator].strip()!='[else]'
            or lines[last].strip()!='[endif]'):
        invalid()
    prefix=lines[opener-1].strip() if opener else ''
    match=SPEAKER.fullmatch(prefix)
    speaker=match[1] if match else None
    basis=[prefix if match else None,lines[opener:separator+1],lines[last]]
    spans=[]
    for number in range(separator+1,last):
        line=lines[number]
        if line.lstrip().startswith(('@',';','*')):invalid()
        body=line.rstrip('\r\n')
        cursor=depth=0
        local=speaker
        mask=[]
        for tag in [*TOKEN.finditer(body),None]:
            limit=tag.start() if tag else len(body)
            part=body[cursor:limit]
            value=part.strip(SPACE)
            if value:
                if not literal(value):invalid()
                start=cursor+len(part)-len(part.lstrip(SPACE))
                end=start+len(value)
                mask.extend((body[cursor:start],None,body[end:limit]))
                key=f'line-{number+1}{SUFFIX}{len(spans)}'
                spans.append((number,start,end,Unit(key,value,speaker=local,order=len(spans))))
            else:mask.append(part)
            if tag:
                command=tag['name']
                if command not in TAGS:invalid()
                if command=='if':depth+=1
                elif command=='endif':depth-=1
                elif command=='else' and depth!=1:invalid()
                if depth not in (0,1):invalid()
                if command=='ps':
                    role=SPEAKER.fullmatch(tag[0])
                    if not role or spans:invalid()
                    local=role[1]
                mask.append(tag[0])
                cursor=tag.end()
        if depth!=0:invalid()
        mask.append(line[len(body):])
        basis.append(mask)
    if not spans:invalid()
    return spans,sha256(json.dumps(basis,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def unwrap(raw,path):
    return cohort.visual.source_bytes(raw) if path in cohort.WITNESSES else raw

class StaticJapanese:
    api_version=1
    format_id=FORMAT
    version='1.0.0'
    can_write=True

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'scenario'} or
                type(config['scenario'])!=str or config['scenario'] not in MATERIAL):
            raise FormatError('config','Expected a reviewed Seven Days story')

    def parse(self,raw,config):
        self.validate_config(config)
        path=config['scenario']
        spec=MATERIAL[path]
        base=spec['base']
        doc=BASES[base['codec_id']]().parse(raw,base['config'])
        native=unwrap(raw,path)
        if len(native)>MAX_BYTES or not native.startswith(b'\xff\xfe'):invalid()
        lines=native[2:].decode('utf-16-le').splitlines(keepends=True)
        allowed=set(available_guard_lines(lines))
        used={int(u.key.split('-',2)[1])-1 for u in doc.units}
        extra=[]
        for opener,separator,last,pin in spec['blocks']:
            if opener not in allowed or used.intersection(range(separator+1,last)):invalid()
            spans,proof=cells(lines,opener,separator,last)
            if proof!=pin:invalid()
            extra.extend(spans)
        units=doc.units+tuple(replace(u,order=i+len(doc.units)) for i,(*_,u) in enumerate(extra))
        if len(units)>MAX_UNITS or len({u.key for u in units})!=len(units):invalid()
        return replace(doc,format_id=FORMAT,units=units,state=(doc,tuple(extra)))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected checked literals')
        doc=self.parse(document.raw,config)
        if doc!=document or not set(translations)<={u.key for u in doc.units}:invalid()
        path=config['scenario']
        base=MATERIAL[path]['base']
        old,spans=doc.state
        extra={u.key for *_,u in spans}
        legacy={k:v for k,v in translations.items() if k not in extra}
        raw=BASES[base['codec_id']]().render(old,legacy,base['config']) if legacy else old.raw
        lines=unwrap(raw,path)[2:].decode('utf-16-le').splitlines(keepends=True)
        for line,start,end,u in reversed(spans):
            if u.key not in translations:continue
            val=translations[u.key]
            if not literal(val) or val!=val.strip(SPACE) or lines[line][start:end]!=u.source:invalid()
            lines[line]=lines[line][:start]+val+lines[line][end:]
        output=cohort.encode(lines)
        if path in cohort.WITNESSES:output=cohort.project_member(output,path)
        result=self.parse(output,config)
        expected=tuple(replace(u,source=translations.get(u.key,u.source)) for u in doc.units)
        if result.units!=expected:invalid()
        return output

class StaticPackage(cohort.JapaneseChoiceCohortPackage):
    codec_id=PACKAGE
    def scenario_codec(self,path):
        return StaticJapanese() if path in MATERIAL else super().scenario_codec(path)

