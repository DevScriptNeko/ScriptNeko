# SPDX-License-Identifier: GPL-3.0-only
"""Athanasy, loose English translation blocks with source role identifiers."""
from collections.abc import Mapping
from hashlib import sha256
import re
from plugins.vn_renpy_container import scenario as sc
from scriptneko.sdk import Document, Unit, FormatError

CONFIG={'variant':'athanasy-english-source-v1'}
CID='vn_renpy_fresh:english'
SPEAKERS=frozenset('This Kav Pol Dio Scaf Bitt Kvirin Brick Oro Kai Brigitte OldMiner Bom Well Gulo MainEngi Noi Mssngr Scaf0 Dm Police Peter Kim Frank Kaminsky Girl creature Dw Lid Brigitte3 Zob Head CapAni Norm Str Inc Veg Mic Gigant Strngr Sec Suc Haidry Brigitte2 Dra'.split())
EXTRA=re.compile(r'\{\}|%[dBYHM]')


def check(ok):
    if not ok:
        raise FormatError('variant','Expected a qualified English translation block and its original placeholders')


def controls(text):
    check(type(text) is str and len(text)<=sc.MAX_LITERAL and sc._valid_text(text))
    markers=tuple(EXTRA.findall(text))
    ordinary=sc._controls(EXTRA.sub('X',text))
    check(ordinary is not None and ordinary[1])
    return markers,ordinary[0]


class English:
    format_id=CID
    version='1.0.0'
    api_version=1

    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CONFIG)

    def parse(self,raw,config):
        self.validate_config(config)
        check(type(raw) is bytes and 0<len(raw)<=sc.MAX_BYTES)
        try:
            text=raw.decode('utf-8-sig')
        except UnicodeError as exc:
            raise FormatError('unicode','Expected UTF-8 English source') from exc
        offset=3 if raw.startswith(b'\xef\xbb\xbf') else 0
        section=None
        pending=False
        units=[]; spans=[]
        for i,line in enumerate(text.splitlines(True),1):
            check(i<=sc.MAX_LINES)
            code=line.rstrip('\r\n')
            begin=offset
            offset+=len(line.encode())
            if not code.strip() or code.lstrip().startswith('#'):
                continue
            head=re.fullmatch(r'translate english (\w+): *',code)
            if head:
                check(not pending)
                section=head[1]
                continue
            entry=re.match(r' +(\w+) +',code)
            check(section and entry)
            name=entry[1]
            literal=sc._literal(code,entry.end())
            check(literal and not code[literal[0]:].strip(' '))
            stop,value,quote=literal
            speaker=None
            if section=='strings':
                check(name==('new' if pending else 'old'))
                pending=not pending
                if pending or not value:
                    continue
            else:
                check(name in SPEAKERS)
                speaker=name
            check(len(units)<sc.MAX_UNITS)
            start=begin+len(code[:entry.end()+1].encode())
            end=begin+len(code[:stop-1].encode())
            units.append(Unit('line-%06d'%i,value,speaker=speaker,order=i-1))
            spans.append((start,end,quote,controls(value)))
        check(not pending and offset==len(raw) and section)
        return Document(CID,raw,tuple(units),(sha256(raw).digest(),tuple(spans)))

    def render(self,document,translations,config):
        check(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        check(base==document)
        targets=dict(translations)
        check(set(targets)<={u.key for u in base.units})
        pieces=[]; pos=0; wanted=[]; size=len(base.raw)
        for u,(start,end,quote,tokens) in zip(base.units,base.state[1],strict=True):
            target=targets.get(u.key,u.source)
            check(controls(target)==tokens)
            wanted.append((u.key,target,u.speaker))
            if target!=u.source:
                data=sc._encode(target,quote)
                size+=len(data)-(end-start)
                check(size<=sc.MAX_BYTES)
                pieces.extend((base.raw[pos:start],data));pos=end
        pieces.append(base.raw[pos:])
        out=b''.join(pieces)
        actual=self.parse(out,config)
        check([(u.key,u.source,u.speaker) for u in actual.units]==wanted)
        return out
