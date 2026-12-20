# SPDX-License-Identifier: GPL-3.0-only
"""Isolated Ren'Py 8.3 dual-literal nsay projection, exact Amrilato English source."""
from dataclasses import replace
from hashlib import sha256
import struct,zlib,re,json
from . import amrilato_narration as narr
from . import amrilato_english_markers as marks
from .compiled import _frame,_controls,TRANSLATE_SAY_VARIANT,MAX_BYTES
from .compiled_graph import parse_graph,MAX_PICKLE,MAX_LITERAL
from .compiled_ui import attrs,symbol
from scriptneko.sdk import Document,FormatError,Unit
NAME_PIN='cc558a0c31d9f93910e459647818532898712ec9a7c30d76cd2b3a1d58fb9262'
ID='vn_renpy_container:amrilato-english-custom-speech'
# A private subset with two stock escape forms. Never interpret arguments.
PAIR=re.compile(r'nsay +([A-Za-z_][A-Za-z0-9_]*) +"((?:[^"\\\r\n]|\\["n])*)"([^\r\n]*)')
def guard(ok):
    if not ok:raise FormatError('literal','Expected the exact English Amrilato nsay pair')
def unpack(line,role):
    guard(type(line) is str and len(line)<65536)
    match=PAIR.fullmatch(line)
    guard(match and match[1]==role)
    value=re.sub(' +',' ',match[2]).replace(r'\n','\n').replace(r'\"','"')
    return value,match.start(2),match.end(2)
def paired(line,alias,stock,value):
    before,start,end=unpack(line,alias)
    guard(before==stock and type(value) is str and value.strip() and '\\' not in value and len(value)<=65000)
    guard(not any(ord(c)<32 and c!='\n' for c in value) and '  ' not in value)
    marks.check(stock,value)
    new=line[:start]+value.replace('"',r'\"').replace('\n',r'\n')+line[end:]
    guard(unpack(new,alias)[0]==value)
    return new
def pack(value):
    raw=value.encode('utf8','strict')
    guard(len(raw)<=MAX_LITERAL)
    return b'X'+struct.pack('<I',len(raw))+raw
def bindings(raw,config):
    frame=_frame(raw,TRANSLATE_SAY_VARIANT)
    guard(sha256(frame.inactive).hexdigest() in marks.ENGLISH and tuple(config['definitions'].items())==marks.DEFINITIONS)
    names=config['names']
    guard(sha256(json.dumps(dict(names),sort_keys=True).encode()).hexdigest()==NAME_PIN)
    graph=parse_graph(frame.payload,symbolic_items=True,ascii_int=True)
    nodes=graph.nodes; pairs={}
    for i,n in enumerate(nodes):
        if symbol(graph,i)!=('renpy.ast','UserStatement'):continue
        row=attrs(graph,i)
        li=row['line'][0];line=nodes[li].value
        if not line.startswith('nsay '):continue
        cmd,body=nodes[row['parsed'][0]].children
        guard(tuple(nodes[j].value for j in nodes[cmd].children)==('nsay',))
        actor,pos,args=nodes[body].children
        guard(symbol(graph,actor)==('renpy.ast','PyExpr'))
        alias=nodes[nodes[nodes[actor].children[1]].children[0]].value
        text=nodes[pos].value
        guard(alias in {'None','ruka','rin','grocer','rei'} and unpack(line,alias)[0]==text)
        if not text:
            guard(alias=='rin' and len(graph.incoming[pos])>1)
            continue
        guard(_controls(text) and _controls(text)[1] and text.strip())
        for j in (li,pos):
            node=nodes[j]
            guard(node.kind=='unicode' and len(graph.incoming[j])==1 and frame.payload[node.start:node.stop]==pack(node.value))
        who=None if alias=='None' else names[alias]
        key=f'amrilato-nsay-{pos:06d}'
        guard(key not in pairs)
        pairs[key]=(Unit(key,text,order=pos,speaker=who),alias,nodes[li],nodes[pos])
    return frame,pairs
def update(frame,replacements):
    start=0;blocks=[];size=len(frame.payload)
    for node,value in sorted(replacements,key=lambda row:row[0].start):
        guard(start<=node.start<node.stop<=len(frame.payload))
        encoded=pack(value);size+=len(encoded)-(node.stop-node.start)
        guard(size<=MAX_PICKLE)
        blocks.extend((frame.payload[start:node.start],encoded));start=node.stop
    blocks.append(frame.payload[start:])
    payload=zlib.compress(b''.join(blocks),9)
    frame_bytes=frame.inactive+payload+frame.trailer
    result=b'RENPY RPC2'+struct.pack('<6I',1,46,len(frame.inactive),2,46+len(frame.inactive),len(payload))+bytes(12)+frame_bytes
    guard(len(result)<=MAX_BYTES)
    return result
class EnglishCustomSpeech:
    api_version=1
    version='1.0.0'
    format_id=ID
    def parent(self,config):
        return narr.AmrilatoNarratorContinuations() if 'narration_links' in config else narr.CharacterNamedRpyc()
    def validate_config(self,config):
        guard(config['variant']==TRANSLATE_SAY_VARIANT)
        self.parent(config).validate_config(config)
    def parse(self,raw,config):
        self.validate_config(config)
        base=self.parent(config).parse(raw,config)
        _,pairs=bindings(raw,config)
        rows=tuple(sorted(base.units+tuple(v[0] for v in pairs.values()),key=lambda u:u.order))
        guard(len({r.order for r in rows})==len(rows))
        return Document(ID,raw,rows,None,base.diagnostics)
    def render(self,document,translations,config):
        checked=self.parse(document.raw,config)
        guard(document==checked)
        selected=narr.targets(translations,{u.key for u in checked.units})
        if not selected:return checked.raw
        parent=self.parent(config)
        base=parent.parse(checked.raw,config)
        ordinary={u.key:selected[u.key] for u in base.units if u.key in selected}
        raw=parent.render(base,ordinary,config) if ordinary else checked.raw
        frame,pairs=bindings(raw,config)
        replacements=[]
        for key,(unit,alias,line,text) in pairs.items():
            value=selected.get(key,unit.source)
            if value!=unit.source:
                replacements.extend([(line,paired(line.value,alias,unit.source,value)),(text,value)])
        result=update(frame,replacements) if replacements else raw
        fresh=self.parse(result,config)
        guard(tuple(replace(r,source=selected.get(r.key,r.source)) for r in checked.units)==fresh.units)
        return result
