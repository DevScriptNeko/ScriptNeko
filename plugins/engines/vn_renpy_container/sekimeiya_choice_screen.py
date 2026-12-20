# SPDX-License-Identifier: GPL-3.0-only
"""Exact bounded Ren’Py caption expression for the admitted Sekimeiya screen."""

import ast
from hashlib import sha256
from struct import pack
import zlib

from .compiled import _controls, _frame
from . import compiled_graph
from .compiled_ui import attrs, symbol

ARCHIVE_PIN = '58ae7641d3c1ffbf7c038a81e5cd508c76bf468995c1efb109d1865c0f07508b'
DIALECT = 'rpyc-7.4.4.1439-unlocked-literals-v1'
SCREEN = '4626c1ff47d14d67d4e008086ca2066917f42a8b677008efebd30282aabf3985'
STRUCTURE = '48766e808de4dd5973a70b58a6548dd5f0f5616b4ee9120669cb8a512b9a5e39'
DISPLAY = 'val.caption'
LIMIT = 65536


def need(condition,message):
    if not condition:
        raise ValueError(message)


def slot(raw, expected_structure=STRUCTURE):
    frame=_frame(raw,DIALECT)
    graph=compiled_graph.parse_graph(frame.payload,symbolic_items=True,ascii_int=True)
    statement=attrs(graph,3263)
    node=graph.nodes[3279]
    need(symbol(graph,3263)==('renpy.sl2.slast','SLDisplayable')
         and graph.nodes[statement['displayable'][0]].value==('renpy.text.text','Text')
         and statement['positional'][0]==3278 and graph.nodes[3278].children==[3282]
         and symbol(graph,3282)==('renpy.ast','PyExpr') and graph.nodes[3282].children[1]==3281
         and graph.nodes[3281].children[0]==3279 and graph.incoming[3279]==[(3281,0)]
         and graph.incoming[3282]==[(3278,0)] and graph.nodes[3241].value=='val.action'
         and node.kind=='unicode' and frame.payload[node.start:node.start+1]==b'X',
         'The exact visible caption Text expression changed')
    fixed=frame.inactive+frame.payload[:node.start]+frame.payload[node.stop:]+frame.trailer
    need(expected_structure is None or sha256(fixed).hexdigest()==expected_structure,'Screen data outside the exact display expression changed')
    return frame,node


def expression(admitted,edits):
    need(edits.keys()<=admitted.keys(),'A caption edit targets an unknown native question and value')
    rendered=[]
    for identity,target in sorted(edits.items()):
        baseline=admitted[identity]
        controls=_controls(baseline)
        need(type(target) is str and target.strip() and len(target.encode())<=512
             and controls is not None and controls==_controls(target),'A caption changes native formatting')
        if baseline==target:
            continue
        location,value=identity
        path,when,ordinal=location
        key=f'((u{ascii(path)},{when},{ordinal}),u{ascii(value)})'
        rendered.append(key+':u'+ascii(target))
    if not rendered:
        return DISPLAY
    return ('({' + ','.join(rendered) + '}.get((val.action.location,val.action.value),val.caption) '
            'if isinstance(val.action,renpy.ui.ChoiceReturn) else val.caption)')


def readback(raw,admitted,expected_structure=STRUCTURE):
    _,node=slot(raw,expected_structure)
    if node.value==DISPLAY:
        return {}
    need(len(node.value.encode())<=LIMIT,'Choice table grew beyond its verified native extent')
    tree=ast.parse(node.value,mode='eval').body
    need(isinstance(tree,ast.IfExp) and isinstance(tree.body,ast.Call) and isinstance(tree.body.func,ast.Attribute)
         and tree.body.func.attr=='get','Unexpected native display expression')
    result=ast.literal_eval(tree.body.func.value)
    need(type(result) is dict and expression(admitted,result)==node.value,'Choice map changed outside its fixed expression')
    return result


def render(stock,admitted,targets):
    need(sha256(stock).hexdigest()==SCREEN,'Original choice screen differs')
    return apply_rendered_screen(stock,admitted,targets,STRUCTURE)


def repack(frame,node,replacement):
    packed=replacement.encode()
    payload=frame.payload[:node.start]+b'X'+pack('<I',len(packed))+packed+frame.payload[node.stop:]
    active=zlib.compress(payload,9)
    return (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+
            pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)


def apply_rendered_screen(stock,admitted,targets,expected_structure):
    need(not readback(stock,admitted,expected_structure),'The choice renderer already changed')
    command=expression(admitted,targets)
    if command==DISPLAY:
        return stock
    packed=command.encode()
    need(len(packed)<=LIMIT,'Compiled choice expression exceeds the native extent')
    frame,node=slot(stock,expected_structure)
    result=repack(frame,node,command)
    need(readback(result,admitted,expected_structure)=={key:value for key,value in targets.items() if value!=admitted[key]},
         'Patched native choice display values differ')
    return result

