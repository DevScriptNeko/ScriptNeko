# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Ren'Py 8.3 dictionary declarations using a fixed AST subset."""

from hashlib import md5
import json
from pickletools import genops
import struct
import zlib

from .compiled import TRANSLATE_SAY_VARIANT, _controls, _frame
from .compiled_graph import parse_graph
from .distant_default_table import (
    ALLOWED_OPCODES, ast_fields, pickle_dict, pickle_leaf, pickle_list, pickle_node, text_of, value_of,
)

TARGET = 'game/scriptneko_amrilato_dictionary_en.rpyc'


def render(entries):
    lines = ['translate None strings:']
    for key,value in entries.items():
        lines.extend(('    old '+json.dumps(key,ensure_ascii=False), '    new '+json.dumps(value,ensure_ascii=False)))
    return '\n'.join(lines)+'\n'


def admitted(keys,edits):
    entries = {}
    for identity,text in edits.items():
        original,role = keys[identity]
        tokens = _controls(original)
        if (role not in ('ename','ruby') or not original.strip() or tokens is None
                or not isinstance(text,str) or not text.strip() or len(text.encode())>4096
                or _controls(text)!=tokens or text==original or '\r' in text):
            raise ValueError('Unsupported dictionary field or formatting change')
        entries[original] = text
    return entries


def graph_for(raw):
    return parse_graph(_frame(raw,TRANSLATE_SAY_VARIANT).payload,symbolic_items=True,ascii_int=True)


SCRIPT_NAME = TARGET.removesuffix('c')
SCRIPT_VERSION = 5003000
SLOT_HEADER = b'RENPY RPC2'
COMMON = {'name','filename','linenumber','next'}
STATEMENTS = {('renpy.ast',name) for name in ('Init','TranslateString','Return')}
MAX_KEYS = 2937
MAX_BYTES = 32 * 1024**2


def require(condition,message):
    if not condition:
        raise ValueError(message)


def emit_statement(kind,line,ordinal,**fields):
    values = dict(name=(SCRIPT_NAME,1,ordinal),filename=SCRIPT_NAME,linenumber=line,next=None)
    values.update(fields)
    return pickle_node(kind,{key:pickle_leaf(value) for key,value in values.items()})


def carrier(entries):
    require(type(entries) is dict and 1<=len(entries)<=MAX_KEYS,'Invalid dictionary declaration count')
    require(all(type(key) is type(value) is str and key and value and key!=value and len(key.encode())<=4096
                and len(value.encode())<=4096 for key,value in entries.items()),'Expected bounded Unicode dictionary values')
    declarations = [emit_statement('TranslateString',2*ordinal,ordinal,old=key,new=value,
                                   language=None,newloc=(SCRIPT_NAME,2*ordinal+1))
                    for ordinal,(key,value) in enumerate(entries.items(),1)]
    metadata = pickle_dict({'version':pickle_leaf(SCRIPT_VERSION),
                            'key':pickle_leaf('unlocked'),'deferred_parse_errors':pickle_dict({})})
    root = dict(name=pickle_leaf((SCRIPT_NAME,1,0)),filename=pickle_leaf(SCRIPT_NAME),
                linenumber=pickle_leaf(1),next=pickle_leaf(None),priority=pickle_leaf(0),block=pickle_list(declarations))
    finish = emit_statement('Return',2*len(entries)+2,len(entries)+1,expression=None)
    raw = b'\x80\x02'+metadata+pickle_list((pickle_node('Init',root),finish))+b'\x86.'
    require(len(raw)<=MAX_BYTES,'Dictionary declaration data exceeds the supported budget')
    encoded = zlib.compress(raw,9)
    out = (SLOT_HEADER+struct.pack('<III',1,46,len(encoded))+struct.pack('<III',2,46+len(encoded),len(encoded))
           + bytes(12)+encoded+encoded+md5(render(entries).encode('utf-8'),usedforsecurity=False).digest())
    verify(out,entries)
    return out


def verify(raw, entries):
    frame = _frame(raw,TRANSLATE_SAY_VARIANT)
    require(frame.slot==2 and zlib.decompress(frame.inactive)==frame.payload
            and frame.trailer==md5(render(entries).encode('utf-8'),usedforsecurity=False).digest(),
            'Dictionary native slot or source digest differs')
    require({op.name for op,_,_ in genops(frame.payload)}<=ALLOWED_OPCODES,'Foreign opcode in dictionary table')
    ast = graph_for(raw)
    require({node.value for node in ast.nodes if node.kind=='global'}==STATEMENTS,'Foreign statement in dictionary table')
    root = ast.nodes[ast.root]
    require(root.kind=='tuple' and len(root.children)==2,'Unexpected dictionary envelope')
    meta,program = (ast.nodes[i] for i in root.children)
    require(meta.kind=='dict' and program.kind=='list' and len(program.children)==2,'Unexpected dictionary root')
    metadata = {text_of(ast,a):ast.nodes[b] for a,b in zip(meta.children[::2],meta.children[1::2],strict=True)}
    require(set(metadata)=={'version','key','deferred_parse_errors'} and metadata['version'].value==SCRIPT_VERSION
            and metadata['key'].value=='unlocked' and metadata['deferred_parse_errors'].kind=='dict'
            and not metadata['deferred_parse_errors'].children,'Unexpected dictionary metadata')
    head,tail = program.children
    first = ast_fields(ast,head,'Init',COMMON|{'priority','block'})
    last = ast_fields(ast,tail,'Return',COMMON|{'expression'})
    listing = ast.nodes[first.pop('block')]
    require(listing.kind=='list' and len(listing.children)==len(entries),'Dictionary declaration list changed')
    require(value_of(ast,first.pop('priority'))==0 and value_of(ast,last.pop('expression')) is None,
            'Dictionary contains non-declarative initialization')
    states = [first]
    for ordinal,(state,(key,value)) in enumerate(zip(listing.children,entries.items(),strict=True),1):
        fields = ast_fields(ast,state,'TranslateString',COMMON|{'old','new','language','newloc'})
        values = tuple(value_of(ast,fields.pop(field)) for field in ('old','new','language','newloc'))
        require(values==(key,value,None,(SCRIPT_NAME,2*ordinal+1)),'An English lookup or value changed')
        states.append(fields)
    states.append(last)
    for number,fields in enumerate(states):
        values = tuple(value_of(ast,fields[key]) for key in ('name','filename','linenumber','next'))
        expected = ((SCRIPT_NAME,1,number),SCRIPT_NAME,2*number if number else 1,None)
        require(values==expected,'A declaration escaped its bounded sidecar location')


def extract(raw):
    require(type(raw) is bytes and len(raw)<=MAX_BYTES,'Unexpected native declaration bytes')
    frame=_frame(raw,TRANSLATE_SAY_VARIANT)
    require({op.name for op,_,_ in genops(frame.payload)}<=ALLOWED_OPCODES,'Foreign opcode in dictionary table')
    graph=graph_for(raw)
    require({node.value for node in graph.nodes if node.kind=='global'}==STATEMENTS,'Foreign statement in dictionary table')
    envelope=graph.nodes[graph.root]
    require(envelope.kind=='tuple' and len(envelope.children)==2,'Unexpected dictionary envelope')
    body=graph.nodes[envelope.children[1]]
    require(body.kind=='list' and len(body.children)==2,'Unexpected dictionary statements')
    init=ast_fields(graph,body.children[0],'Init',COMMON|{'priority','block'})
    declarations=graph.nodes[init['block']]
    require(declarations.kind=='list' and 1<=len(declarations.children)<=MAX_KEYS,'Unexpected English declarations')
    result={}
    for item in declarations.children:
        fields=ast_fields(graph,item,'TranslateString',COMMON|{'old','new','language','newloc'})
        key,value=(value_of(graph,fields[name]) for name in ('old','new'))
        require(type(key) is type(value) is str and key not in result,'Native dictionary key type or identity differs')
        result[key]=value
    require(carrier(result)==raw,'The compiled table is not canonical')
    return result
