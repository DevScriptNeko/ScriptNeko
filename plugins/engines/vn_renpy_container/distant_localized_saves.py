# SPDX-License-Identifier: GPL-3.0-only
"""Exact JA/SC/TC save templates, preserving native lookup keys and directives."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re
import struct
import zlib

from .character_names import CharacterNamedRpyc
from .compiled import MAX_BYTES, MAX_PICKLE, _frame, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import exclusive_attrs, symbol
from scriptneko.sdk import Cancellation, Document, FormatError, Unit


FORMAT = 'vn_renpy_container:distant-localized-save-screens'
NATIVE = 'rpyc-7.3.5.606-unlocked-literals-menu-selfref-v2'
SHA = re.compile(r'[0-9a-f]{64}')
ROLES = {62:'year',76:'month',90:'day',104:'time',118:'caption'}
NATIVE_ROWS = (28,48,*ROLES,132,146,160,174)
SCOPED_KEYS = frozenset(f'rpyc-slot-02-literal-{index+8:06d}' for index in ROLES)
LIMIT = 1024
FONT = '{font=juliamo.ttf}'
CAPTION = ('[save_name!t]','\n','{size=14}','[file_year]','[file_month]','[file_day]','[file_time]','{/size}')
DATE_TOKENS = {'year':('%Y',),'month':('%m',),'day':('%d',),'time':('%H','%M')}
TOKEN = re.compile(r'\[[^\r\n\[\]]+\]|\{[^\r\n{}]+\}|%[A-Za-z%]|\n')
LEFTOVER = re.compile(r'[\[\]{}%\x00-\x1f\x7f-\x9f]')


def fail(code,message):
    raise FormatError(code,message)


def checked_text(text,role,branch):
    if type(text) is not str or len(text)>LIMIT or not text.strip():
        fail('control','Save captions and date formats need nonempty bounded Unicode text')
    if role=='caption':
        expected=CAPTION
    else:
        expected=DATE_TOKENS[role]
        if branch!='jp':
            expected=(FONT,*expected,'{/font}')
    if tuple(TOKEN.findall(text))!=expected or LEFTOVER.search(TOKEN.sub('',text)):
        fail('control','Preserve every save variable, font tag and date directive in its original order')
    if role in ('month','day') and not text.startswith(expected[0]):
        fail('control','Keep the original opening month or day field for native zero removal')
    try:
        text.encode('utf8','strict')
    except UnicodeError:
        fail('text','Expected Unicode scalar values')
    return text


def native_layout(raw,branch,cancellation):
    frame=_frame(raw,NATIVE)
    if frame.slot!=2:
        fail('source_fingerprint','Expected a native two-slot Distant screen')
    graph=parse_graph(frame.payload,cancellation,symbolic_items=True)
    rows={}
    for index in range(len(graph.nodes)):
        cancellation.check()
        if symbol(graph,index)!=('renpy.ast','TranslateString'):
            continue
        owned=exclusive_attrs(graph,index)
        if owned is None or not {'old','new','language'}<=owned[1].keys():
            fail('source_fingerprint','Invalid native TranslateString record')
        owner,table=owned
        language,original,assigned=(table[key][0] for key in ('language','old','new'))
        leaf=graph.nodes[assigned]
        if (_text_name(graph.nodes[language]) != branch or graph.nodes[original].kind!='unicode'
                or leaf.kind!='unicode' or frame.payload[leaf.start:leaf.start+1]!=b'X'
                or graph.incoming[assigned]!=[(owner,table['new'][1])]
                or index in ROLES and assigned!=index+8):
            fail('source_fingerprint','A save-table record is not an exclusive Unicode lookup value')
        rows[index]=leaf
    if set(rows)!=set(NATIVE_ROWS):
        fail('source_fingerprint','Unexpected native save-table statement identities')
    return frame,rows


def shape_pin(frame,rows):
    # Normalize precisely the eleven native localized values, while retaining
    # their token positions, all original lookup keys, and both slot identities.
    signature=sha256(frame.inactive)
    offset=0
    for leaf in sorted(rows.values(),key=lambda node:node.start):
        if leaf.start<offset:
            fail('source_fingerprint','Shared native values are outside the save-table format')
        signature.update(frame.payload[offset:leaf.start]); signature.update(b'X'+bytes(4))
        offset=leaf.stop
    signature.update(frame.payload[offset:]); signature.update(frame.trailer)
    return signature.hexdigest()


def replace_rows(frame,rows,changes):
    parts, at=[],0
    for index,node in sorted(rows.items(), key=lambda item:item[1].start):
        if index not in changes:
            continue
        encoded=changes[index].encode('utf8')
        parts.extend((frame.payload[at:node.start], b'X'+struct.pack('<I',len(encoded))+encoded))
        at=node.stop
    parts.append(frame.payload[at:])
    payload=b''.join(parts)
    if len(payload)>MAX_PICKLE:
        fail('limit','Native save-table graph exceeds its byte limit')
    active=zlib.compress(payload,9)
    result=(b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
            +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
    if len(result)>MAX_BYTES:
        fail('limit','Native RPYC exceeds its byte limit')
    return result


class DistantLocalizedSaveScreens:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()
        self.parent=CharacterNamedRpyc()

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'native','branch','shape_sha256'}
                or type(config['branch']) is not str or config['branch'] not in ('jp','sc','tc')
                or type(config['shape_sha256']) is not str or SHA.fullmatch(config['shape_sha256']) is None
                or not isinstance(config['native'],Mapping) or config['native'].get('variant')!=NATIVE):
            fail('config','Select a fingerprinted Distant Japanese or Chinese save screen')
        self.parent.validate_config(config['native'])

    def inspect(self,raw,config):
        self.validate_config(config)
        branch=config['branch']
        frame,rows=native_layout(raw,branch,self.cancellation)
        if shape_pin(frame,rows)!=config['shape_sha256']:
            fail('source_fingerprint','Distant save table or immutable lookup keys changed')
        parent=self.parent.parse(raw,config['native'])
        # Some authored control-only values can also become generically
        # editable once prose is inserted. Expose each under one stable key.
        ordinary=tuple(unit for unit in parent.units if unit.key not in SCOPED_KEYS)
        if len(ordinary)!=6:
            fail('source_fingerprint','Previous native save-table fields no longer match')
        extra=tuple(Unit(f'distant-save-{role}',checked_text(rows[i].value,role,branch),order=i)
                    for i,role in ROLES.items())
        return Document(FORMAT,raw,ordinary+extra,None,parent.diagnostics),parent,frame,rows

    def parse(self,raw,config):
        return self.inspect(raw,config)[0]

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=FORMAT:
            fail('snapshot','Expected the original Distant localized save document')
        checked,parent,_,_=self.inspect(document.raw,config)
        if checked!=document:
            fail('snapshot','Native save document changed')
        initial={unit.key:unit for unit in checked.units}
        values=targets(translations,initial.keys())
        if checked!=document:
            fail('snapshot','Save document changed while capturing translations')
        ordinary={u.key:values[u.key] for u in parent.units if u.key in values}
        extra={i:checked_text(values[key],role,config['branch']) for i,role in ROLES.items()
               if (key:=f'distant-save-{role}') in values and values[key]!=initial[key].source}
        rendered=self.parent.render(parent,ordinary,config['native']) if ordinary else checked.raw
        if extra:
            frame,rows=native_layout(rendered,config['branch'],self.cancellation)
            rendered=replace_rows(frame,rows,extra)
        fresh=self.parse(rendered,config)
        expected=tuple(replace(unit,source=values.get(unit.key,unit.source)) for unit in checked.units)
        if fresh.units!=expected:
            fail('verification','Native save-table readback differs outside requested values')
        return rendered
