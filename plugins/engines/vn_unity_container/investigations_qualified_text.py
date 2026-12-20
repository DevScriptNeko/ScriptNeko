# SPDX-License-Identifier: GPL-3.0-only
"""Whole-record Collection dialogue fields, with opaque native commands.

Numeric operand widths reuse observed interface facts from the pinned Aclios
Collection converters (MIT notice in licenses/aclios-aaic-MIT.txt). Speaker
assignments are deliberately absent: command names alone do not prove those.
"""
from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from,pack
from .investigations_metadata import load as load_metadata
from scriptneko.sdk import Document,Unit,FormatError
from .investigations_text import records,row_words,literal,rewrite,Span,GK1_CONTROL,U16,U32
from .freeze import configuration,mapping
from .snapshot import same

VARIANT='investigations-collection-whole-record-text-v2'
MAX_BYTES=8*1024**2
WIDTHS=load_metadata('investigations_message_widths.json')['games']
TABLES={game:{int(k,16):v for k,v in data['widths'].items()} for game,data in WIDTHS.items()}


def fail(code,message):raise FormatError(code,message)


@dataclass(frozen=True)
class Native:
    prefix:bytes
    body:bytes
    suffix:bytes


def native(raw):
    if type(raw) is not bytes or not 12<=len(raw)<=MAX_BYTES:fail('limit','Bounded native Investigations TextAsset required')
    name=unpack_from('<i',raw)[0]
    if not 1<=name<=4096 or 4+name>len(raw):fail('format','Native TextAsset name extent changed')
    try:text=raw[4:4+name].decode('utf8')
    except UnicodeError as error:raise FormatError('format','Native TextAsset name must be UTF8') from error
    if any(ord(c)<32 for c in text):fail('format','Native TextAsset name contains controls')
    offset=(4+name+3)&~3
    if offset+4>len(raw) or any(raw[4+name:offset]):fail('format','Unknown native name alignment')
    count=unpack_from('<i',raw,offset)[0];end=offset+4+count;aligned=(end+3)&~3
    if not 0<=count<=MAX_BYTES or aligned>len(raw) or any(raw[end:aligned]):fail('bounds','Native binary message payload exceeds its exact extent')
    suffix=raw[aligned:]
    if suffix not in (b'',b'\0'*4):fail('format','Unknown native TextAsset path suffix')
    return Native(raw[:offset],raw[offset+4:end],suffix)


def whole_spans(words,game,widths=None):
    widths = TABLES[game] if widths is None else widths
    width=4 if game=='gk1' else 2;position=start=0;result=[]
    def flush(end):
        if end>start:
            value=''.join(chr(word) for word in words[start:end])
            if any(c.isalpha() for c in value):result.append(Span(start*width,end*width,value,None))
    while position<len(words):
        word=words[position]
        command=word==GK1_CONTROL if game=='gk1' else 0xE000<=word<=0xF8FF
        if command:
            flush(position);head=2 if game=='gk1' else 1
            if position+head>len(words):fail('controls','Truncated native message command header')
            code=words[position+1] if game=='gk1' else word;argc=widths.get(code)
            if argc is None or position+head+argc>len(words):fail('controls','Unknown or truncated native message command operands')
            position+=head+argc;start=position
        else:
            if not literal(word):fail('controls','Unknown nonliteral unit in native message record')
            position+=1
    flush(position)
    return tuple(result)


@dataclass(frozen=True)
class Snapshot:
    digest:bytes
    game:str
    rows:tuple
    fields:tuple


class InvestigationsQualifiedText:
    api_version,version=1,'1.0.0'
    format_id='vn_unity_container:investigations-qualified-text'

    def command_widths(self, game):
        return TABLES[game]

    @staticmethod
    def config(config):
        try:safe=configuration(config)
        except ValueError as error:raise FormatError('config','Unstable native message configuration') from error
        if set(safe)!= {'variant','game'} or safe['variant']!=VARIANT or safe['game'] not in ('gk1','gk2'):
            fail('config','Select an exact Investigations Collection game message layout')
        return safe

    def validate_config(self,config):
        self.config(config)

    def parse(self,raw,config):
        config=self.config(config);game=config['game'];source=native(raw);rows=records(source.body,game)
        if rows is None:
            if game=='gk1' and source.body==b'\0'*4:rows=()
            else:fail('format','Only canonical Collection message tables are editable')
        fields=[];units=[];widths=self.command_widths(game)
        for ordinal,row in enumerate(rows):
            for part,span in enumerate(whole_spans(row_words(source.body,row,game),game,widths)):
                key=f'record-{ordinal:05d}-part-{part:04d}';fields.append((key,ordinal,span))
                units.append(Unit(key,span.text,order=len(units)))
        if len(units)>100000:fail('limit','Native message field count exceeds its explicit bound')
        return Document(self.format_id,raw,tuple(units),Snapshot(sha256(raw).digest(),game,rows,tuple(fields)))

    def render(self,document,translations,config):
        config=self.config(config)
        if type(document) is not Document or document.format_id!=self.format_id:fail('snapshot','Expected the original native message document')
        current=self.parse(document.raw,config)
        if not same(document,current):fail('snapshot','Native message source snapshot changed')
        try:captured=mapping(translations,100000)
        except ValueError as error:raise FormatError('mapping','Invalid native dialogue replacements') from error
        if not same(document,current):fail('snapshot','Native message snapshot changed during caller callbacks')
        known={key:(row,span) for key,row,span in current.state.fields};edits={}
        for key,value in captured.items():
            if key not in known:fail('unknown_key','Unknown native message field')
            if type(value) is not str:fail('translation','Native message replacements must be plain strings')
            row,span=known[key]
            if value!=span.text:edits.setdefault(row,[]).append((span,value))
        if not edits:return document.raw
        for selected in edits.values():selected.sort(key=lambda item:item[0].start)
        source=native(document.raw);body=rewrite(source.body,current.state.game,current.state.rows,edits)
        result=source.prefix+pack('<i',len(body))+body
        result+=bytes(-len(result)%4)+source.suffix
        fresh=self.parse(result,config)
        if [(u.key,u.source) for u in fresh.units]!=[(u.key,captured.get(u.key,u.source)) for u in current.units]:
            fail('controls','Edited native message fields did not round-trip in their original order')
        if not same(document,current):fail('snapshot','Native message source changed during rebuild')
        return result
