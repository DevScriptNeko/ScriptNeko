# SPDX-License-Identifier: GPL-3.0-only
"""Pinned declarative English UI table and inert inspection for Distant Memoraĵo."""

import ast
from hashlib import md5
import json
from pickletools import genops
import struct
import zlib

from .compiled import _frame, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import attrs, exclusive_attrs, scalar, symbol
from .distant_localized_saves import LEFTOVER, LIMIT, TOKEN


CONFIG = {'variant': 'rpa-3.0-python2-single-segment-v1'}
NATIVE = 'rpyc-7.3.5.606-unlocked-literals-menu-selfref-v2'
SCRIPT_PIN = '6925c51689e6cb642840504dc755e7ceeb49d905b238b8c8adade089ae8d38ee'


def expression(graph, statement, field):
    info = attrs(graph, statement)
    if info is None or field not in info:
        return None
    raw = info[field][0]
    leaf = scalar(graph, raw)
    return _text_name(graph.nodes[raw if leaf is None else leaf])


def python_code(graph, statement):
    node = attrs(graph, statement)['code'][0]
    state = graph.nodes[graph.nodes[node].state]
    raw = state.children[1]
    leaf = scalar(graph, raw)
    return _text_name(graph.nodes[raw if leaf is None else leaf])


def translated_calls(node):
    tree = ast.parse(node.value)
    results = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != '_':
            continue
        if (call.keywords or len(call.args) != 1 or not isinstance(call.args[0], ast.Constant)
                or type(call.args[0].value) is not str):
            raise ValueError('Unexpected native translation argument')
        results.append(call.args[0].value)
    return results


FILENAME='scriptneko_distant_en_ui.rpyc'


VERSION=5003000


SLOT_HEADER=b'RENPY RPC2'


KEYWORDS=('year','month','day','time','caption','title')


ALLOWED_OPCODES={'PROTO','EMPTY_DICT','MARK','SHORT_BINSTRING','BININT','SETITEMS','EMPTY_LIST','APPENDS',
                 'GLOBAL','EMPTY_TUPLE','NEWOBJ','NONE','BINUNICODE','TUPLE','TUPLE2','BUILD','STOP'}


def require(condition,message):
    if not condition:
        raise ValueError(message)


def base_lookup_keys(screens,options,cancellation=None):
    opts=parse_graph(_frame(options,NATIVE).payload,cancellation,symbolic_items=True)
    title,=(ast.parse(python_code(opts,i),mode='eval').body.args[0].value for i in range(len(opts.nodes))
            if symbol(opts,i)==('renpy.ast','Define') and expression(opts,i,'varname')=='window_title')
    screen=parse_graph(_frame(screens,NATIVE).payload,cancellation,symbolic_items=True)
    formatted=['%Y','%m','%d',', %H:%M']
    require(all(sorted(translated_calls(screen.nodes[index]))==sorted(formatted) for index in (2835,3196)),
            'Base date format call sites changed')
    one=translated_calls(screen.nodes[2954])
    require(len(one)==1 and one==translated_calls(screen.nodes[3315]),'Base save-template call sites changed')
    for display_id,leaf_id in ((2918,2954),(3279,3315)):
        display=attrs(screen,display_id)
        require(symbol(screen,display_id)==('renpy.sl2.slast','SLDisplayable')
                and screen.nodes[display['displayable'][0]].value==('renpy.text.text','Text'),
                'Base save-template consumer is not native Text')
        actual,=screen.nodes[display['positional'][0]].children
        require(symbol(screen,actual)==('renpy.ast','PyExpr') and screen.nodes[actual].children[1] in
                {parent for parent,_ in screen.incoming[leaf_id]},'Base caption expression is not the exact Text argument')
        kw=screen.nodes[display['keyword'][0]]
        require(all(text_of(screen,screen.nodes[entry].children[0])!='substitute' for entry in kw.children),
                'Base Text consumer overrides native substitution')
    return dict(zip(KEYWORDS,(*formatted,one[0],title),strict=True))


def prepare_values(keys,updates):
    require(type(updates) is dict and updates and updates.keys()<=keys.keys(),
            'Select at least one known English title, caption or date field')
    result={}
    for field in KEYWORDS:
        if field not in updates:
            continue
        baseline,value=keys[field],updates[field]
        require(type(value) is str and 0<len(value)<=LIMIT and value.strip(), 'Every field needs bounded Unicode text')
        tokens=TOKEN.findall(baseline) if field!='title' else []
        require(TOKEN.findall(value)==tokens and LEFTOVER.search(TOKEN.sub('',value)) is None,
                'Preserve the exact ordered date directives, save variables and tags')
        require(field not in ('month','day') or value.startswith(tokens[0]),
                'Preserve native month or day opening for leading-zero removal')
        value.encode('utf8','strict')
        if baseline!=value:
            result[baseline]=value
    require(result,'At least one effective text change is required')
    return result


def rpy_text(value):
    return 'u'+json.dumps(value,ensure_ascii=False)


def declarative_text(entries):
    payload='translate None strings:\n\n'
    for key,value in entries.items():
        payload+=f'    old {rpy_text(key)}\n    new {rpy_text(value)}\n\n'
    return payload.encode('utf8')


def pickle_leaf(value):
    if value is None:
        return b'N'
    if type(value) is int:
        return b'J'+struct.pack('<i',value)
    if type(value) is str:
        data=value.encode('utf8')
        return b'X'+struct.pack('<I',len(data))+data
    if type(value) is bytes:
        require(len(value)<=255,'Native symbol exceeds short string limit')
        return b'U'+bytes([len(value)])+value
    if type(value) is tuple:
        return b'('+b''.join(map(pickle_leaf,value))+b't'
    raise ValueError('Outside the declarative native value subset')


def pickle_dict(encoded):
    return b'}('+b''.join(pickle_leaf(key.encode('ascii'))+value for key,value in encoded.items())+b'u'


def pickle_list(encoded):
    return b']('+b''.join(encoded)+b'e'


def pickle_node(kind,fields):
    require(kind in ('Init','TranslateString','Return'),'Unsupported native AST class')
    return b'crenpy.ast\n'+kind.encode('ascii')+b'\n)\x81N'+pickle_dict(fields)+b'\x86b'


def location(line,ordinal):
    path='game/'+FILENAME
    return {key:pickle_leaf(value) for key,value in {'name':(path,1,ordinal),'filename':path,
            'linenumber':line,'next':None}.items()}


def make_carrier(entries):
    declarations=[]
    for ordinal,(key,value) in enumerate(entries.items(),1):
        line=3*(ordinal-1)+3
        fields={'old':key,'new':value,'language':None,'newloc':('game/'+FILENAME,line+1)}
        declarations.append(pickle_node('TranslateString',{**location(line,ordinal),
                            **{name:pickle_leaf(value) for name,value in fields.items()}}))
    boot=pickle_node('Init',{**location(1,0),'priority':pickle_leaf(0),'block':pickle_list(declarations)})
    end=pickle_node('Return',{**location(3*len(declarations)+3,len(declarations)+1),'expression':pickle_leaf(None)})
    meta=pickle_dict({'version':pickle_leaf(VERSION),'key':pickle_leaf(b'unlocked')})
    raw=b'\x80\x02'+meta+pickle_list((boot,end))+b'\x86.'
    payload=zlib.compress(raw,9)
    legacy_md5=md5(declarative_text(entries),usedforsecurity=False).digest()
    return (SLOT_HEADER+struct.pack('<III',1,46,len(payload))+struct.pack('<III',2,46+len(payload),len(payload))
            +bytes(12)+payload+payload+legacy_md5)


def text_of(native,index):
    result=_text_name(native.nodes[index])
    if result is None and native.nodes[index].kind=='bytes':
        return native.nodes[index].value.decode('ascii')
    return result


def value_of(native,index):
    node=native.nodes[index]
    if node.kind in ('unicode','bytes'):
        return text_of(native,index)
    if node.kind=='tuple':
        return tuple(value_of(native,part) for part in node.children)
    require(node.kind in ('int','none'),'Invalid declarative literal type')
    return node.value


def ast_fields(native,index,kind,allowed):
    require(symbol(native,index)==('renpy.ast',kind),'Unexpected native statement')
    owned=exclusive_attrs(native,index)
    require(owned is not None and owned[1].keys()==allowed,'Unexpected native fields or shared state')
    return {key:arr[0] for key,arr in owned[1].items()}


def read_shape(native):
    root=native.nodes[native.root]
    require(root.kind=='tuple' and len(root.children)==2,'Invalid RPYC metadata/AST envelope')
    meta,statements=(native.nodes[i] for i in root.children)
    require(meta.kind=='dict' and statements.kind=='list' and len(statements.children)==2,
            'Expected metadata and a two-statement declarative root')
    metadata={text_of(native,k):value_of(native,v) for k,v in zip(meta.children[::2],meta.children[1::2],strict=True)}
    common={'name','filename','linenumber','next'}
    init,ret=statements.children
    initialization=ast_fields(native,init,'Init',common|{'block','priority'})
    closure=ast_fields(native,ret,'Return',common|{'expression'})
    block=native.nodes[initialization.pop('block')]
    require(block.kind=='list' and 1<=len(block.children)<=len(KEYWORDS),'Invalid declarative initialization block')
    rows=[]
    for item in block.children:
        state=ast_fields(native,item,'TranslateString',common|{'old','new','language','newloc'})
        rows.append({key:value_of(native,value) for key,value in state.items()})
    outer={key:{k:value_of(native,v) for k,v in fields.items()}
           for key,fields in (('init',initialization),('return',closure))}
    return metadata,outer,rows


def verify_carrier(raw,entries):
    require(type(raw) is bytes and 0<len(raw)<=30000,'Unexpected declarative RPYC size')
    frame=_frame(raw,NATIVE)
    require(frame.slot==2 and zlib.decompress(frame.inactive)==frame.payload
            and frame.trailer==md5(declarative_text(entries),usedforsecurity=False).digest(),
            'Unexpected compiled slots or declarative source digest')
    parsed=list(genops(frame.payload))
    require({op.name for op,_,_ in parsed}<=ALLOWED_OPCODES,'Executable pickle operations are forbidden')
    native=parse_graph(frame.payload,symbolic_items=True)
    require({n.value for n in native.nodes if n.kind=='global'}=={
        ('renpy.ast','Init'),('renpy.ast','TranslateString'),('renpy.ast','Return')},'Unexpected compiled native symbols')
    metadata,outer,rows=read_shape(native)
    require(metadata=={'version':VERSION,'key':'unlocked'},'Native script metadata differs')
    require(outer['init']['priority']==0 and outer['return']['expression'] is None and len(rows)==len(entries),
            'Compiled output is not a declarative initialization-only script')
    game_relative='game/'+FILENAME
    all_states=[outer['init'],*rows,outer['return']]
    for ordinal,row in enumerate(all_states):
        require(row['name']==(game_relative,1,ordinal) and row['filename']==game_relative and row['next'] is None,
                 'Native script name is not isolated')
    require(all(row['language'] is None and row['newloc']==(game_relative,row['linenumber']+1) for row in rows),
            'Default language or source provenance changed')
    require([(row['old'],row['new']) for row in rows]==list(entries.items()),'Native lookup table differs')
