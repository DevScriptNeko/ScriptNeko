# SPDX-License-Identifier: GPL-3.0-only
"""Exact Kindred English screen captions and three formatted common values."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation,Document,FormatError,Unit

from .compiled import MAX_BYTES,MAX_LITERAL,MAX_PICKLE,CompiledRpycLiterals,_frame
from .compiled_ui import attrs,structural_owner,symbol,ui_controls,ui_spans
from .compiled_graph import parse_graph
from .kindred_actor_names import DECLARATION_PIN,DIALECT
from .kindred_native_speakers import CONFIG,KindredNativeSpeakers,NATIVE,split


ID='vn_renpy_container:kindred-exact-screen-common-display'
VARIANT='kindred-7.1.3.1092-exact-screen-common-v1'
CATALOGUE=json.loads(Path(__file__).with_name('kindred_residual_ui_catalogue.json').read_bytes())
_CONTROL=re.compile(r'\{\}|\[(?:cache_pct|cache_size_mb):\.1f\]|%')


def digest(raw):
    return sha256(raw).hexdigest()


def slots(payload,edits):
    at=0
    for low,high in sorted(edits):
        if not at<=low<high<=len(payload):
            raise FormatError('scope','Kindred display spans overlap or exceed the native payload')
        yield payload[at:low]
        at=high
    yield payload[at:]


def residual_tokens(text):
    if type(text) is not str or not text.strip() or len(text)>MAX_LITERAL or '\x00' in text:
        return None
    plain=_CONTROL.sub('',text)
    if not plain.strip() or any(c in plain for c in '{}[]%'):
        return None
    return tuple(_CONTROL.findall(text))


class KindredResidualDisplay:
    api_version=1
    version='1.0.0'
    format_id=ID
    can_write=True

    def __init__(self,cancellation=None):
        self.cancel=cancellation or Cancellation()
        self.base=KindredNativeSpeakers(self.cancel)
        self.parent=CompiledRpycLiterals(self.cancel)

    def validate_config(self,config):
        if set(config)!={'variant','surface'} or config['variant']!=VARIANT or config['surface'] not in CATALOGUE:
            raise FormatError('config','Select one exact Kindred display surface')

    def _fields(self,native,surface):
        frame=_frame(native,DIALECT)
        record=CATALOGUE[surface]
        if surface=='common':
            graph=parse_graph(frame.payload,self.cancel,symbolic_items=True)
            fields={}
            for row in record['fields']:
                owner,leaf=row['owner'],row['node']
                if symbol(graph,owner)!=('renpy.ast','TranslateString') or not structural_owner(graph,owner):
                    raise FormatError('scope','Kindred formatted translation route changed')
                declared=attrs(graph,owner)
                old=graph.nodes[declared['old'][0]]
                new=graph.nodes[leaf]
                if (declared['new'][0]!=leaf or old.kind!='unicode' or new.kind!='unicode' or
                        digest(old.value.encode('utf-8'))!=row['old_sha256']):
                    raise FormatError('scope','Kindred English lookup identity changed')
                if residual_tokens(new.value)!=tuple(row['controls']):
                    raise FormatError('control','Preserve the native formatted Kindred controls')
                fields[row['key']]=(new.start,new.stop,new.value,None)
            native_doc=self.parent.parse(native,NATIVE)
            legacy=[(span.start,span.stop) for span in native_doc.state.spans if span.editable]
        else:
            _,screen,_,_=ui_spans(native,DIALECT,self.cancel)
            curated={row['key']:row for row in record['fields']}
            fields={}
            for span in screen:
                if span.key in curated:
                    witness=curated[span.key]
                    if span.node!=witness['node'] or span.role!='display' or span.mirror or span.controls!=tuple(witness['controls']):
                        raise FormatError('scope','Kindred screen text changed outside its authored expression')
                    if digest((span.program[:span.begin]+'\x00'+span.program[span.end:]).encode())!=witness['exterior_sha256']:
                        raise FormatError('scope','Kindred screen expression exterior changed')
                    fields[span.key]=(span.start,span.stop,span.source,span)
            legacy=[]
        if (len(fields)!=len(record['fields']) or digest(frame.inactive)!=record['inactive_sha256']
                or digest(frame.trailer)!=record['trailer_sha256']):
            raise FormatError('scope','Kindred display frame differs from its exact English source')
        spans=legacy+[(start,stop) for start,stop,_,_ in fields.values()]
        if digest(b''.join(slots(frame.payload,spans)))!=record['exterior_sha256']:
            raise FormatError('scope','Kindred display source changed outside editable stock fields')
        return frame,fields

    def parse(self,raw,config):
        self.validate_config(config)
        declaration,native=split(raw)
        if digest(declaration)!=DECLARATION_PIN:
            raise FormatError('scope','Kindred character declarations changed')
        base=self.base.parse(raw,CONFIG)
        _,fields=self._fields(native,config['surface'])
        units=base.units+tuple(Unit(key,row[2]) for key,row in fields.items())
        return Document(ID,raw,units,None,base.diagnostics)

    def render(self,document,translations,config):
        if type(document) is not Document or self.parse(document.raw,config)!=document:
            raise FormatError('scope','Expected the original Kindred display snapshot')
        targets=dict(translations)
        known={unit.key:unit for unit in document.units}
        if targets.keys()-known.keys() or any(type(t) is not str or len(t)>MAX_LITERAL for t in targets.values()):
            raise FormatError('text','Expected only projected Kindred display translations')
        base=self.base.parse(document.raw,CONFIG)
        changes={unit.key:targets[unit.key] for unit in base.units if unit.key in targets}
        raw=self.base.render(base,changes,CONFIG) if changes else document.raw
        _,native=split(raw)
        frame,fields=self._fields(native,config['surface'])
        edits=[]
        for key,(a,b,current,span) in fields.items():
            target=targets.get(key,current)
            if target==current:
                continue
            if span is None:
                if residual_tokens(target)!=residual_tokens(current):
                    raise FormatError('control','Preserve the original format or interpolation arguments')
                program=target
            else:
                if ui_controls(target,'display')!=(span.controls,True):
                    raise FormatError('control','Preserve the original display controls')
                program=span.program[:span.begin]+'u'+json.dumps(target,ensure_ascii=True)+span.program[span.end:]
            encoded=program.encode('utf-8')
            if len(encoded)>MAX_LITERAL:
                raise FormatError('limit','Kindred display exceeds its native byte bound')
            edits.append((a,b,b'X'+pack('<I',len(encoded))+encoded))
        if not edits:
            return raw
        payload=frame.payload
        for a,b,body in sorted(edits,reverse=True):
            payload=payload[:a]+body+payload[b:]
        if len(payload)>MAX_PICKLE:
            raise FormatError('limit','Kindred display payload exceeds its native byte bound')
        active=compress(payload,9)
        out=(raw[:-len(native)]+b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+
             pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        if len(out)>MAX_BYTES or self.parse(out,config).units!=tuple(
            replace(unit,source=targets.get(unit.key,unit.source)) for unit in document.units):
            raise FormatError('scope','Kindred display identity changed during native reopen')
        return out
