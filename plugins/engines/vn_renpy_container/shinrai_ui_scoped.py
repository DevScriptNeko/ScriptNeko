# SPDX-License-Identifier: GPL-3.0-only
"""Exact SHINRAI nested screen caption and window-title ownership."""
import ast

from .compiled import _text_name
from .compiled_ui import direct_string, exclusive_attrs, scalar, structural_owner, symbol
from scriptneko.sdk import FormatError

SHINRAI_DIALECT='rpyc-7.1.0.882-unlocked-literals-v1'
SLOTS=((4491,4485,4543),(4649,4643,4701),(4806,4800,4858),(4964,4958,5016),
       (5121,5115,5173),(5279,5273,5331),(5436,5430,5488),(5593,5587,5645))


def verified(condition):
    if not condition:
        raise FormatError('shinrai-ui','Expected the exact native SHINRAI display owner')


def sole_parent(graph,index,edge):
    incoming=graph.incoming[index]
    verified(len(incoming)==1 and incoming[0][1]==edge)
    return incoming[0][0]


def code_field(graph,leaf,owner,owner_symbol,mode):
    verified(graph.nodes[leaf].kind=='unicode' and symbol(graph,owner)==owner_symbol)
    state_id=sole_parent(graph,leaf,1)
    state=graph.nodes[state_id]
    verified(state.kind=='tuple' and len(state.children)==4 and state.children[1]==leaf
             and graph.nodes[state.children[0]].value==1 and _text_name(graph.nodes[state.children[3]])==mode)
    code=sole_parent(graph,state_id,-1)
    verified(symbol(graph,code)==('renpy.ast','PyCode') and structural_owner(graph,owner))
    dictionary,entries=exclusive_attrs(graph,owner)
    verified(entries.get('code',(None,))[0]==code and graph.incoming[code]==[(dictionary,entries['code'][1])])
    if mode=='hide':
        verified(graph.nodes[entries['hide'][0]].value is True and _text_name(graph.nodes[entries['store'][0]])=='store')
    return code


def slot_text(source):
    try:
        statements=ast.parse(source,mode='exec').body
    except (SyntaxError,ValueError,RecursionError):
        return None
    if len(statements)!=1 or not isinstance(setter:=statements[0],ast.Assign) or len(setter.targets)!=1:
        return None
    target=setter.targets[0]
    if not isinstance(target,ast.Name) or target.id!='file_text':
        return None
    program=setter.value
    if not (isinstance(program,ast.BinOp) and isinstance(program.op,ast.Mod)
            and isinstance(program.left,ast.Constant) and program.left.value=='%s\n  %s'
            and isinstance(program.right,ast.Tuple) and len(program.right.elts)==2):
        return None
    timing,name=program.right.elts
    if not (isinstance(timing,ast.Call) and isinstance(timing.func,ast.Name) and timing.func.id=='FileTime'
            and len(timing.args)==1 and isinstance(timing.args[0],ast.Name) and timing.args[0].id=='number'
            and [kw.arg for kw in timing.keywords]==['empty'] and isinstance(name,ast.Call)
            and isinstance(name.func,ast.Name) and name.func.id=='FileSaveName'
            and not name.keywords and len(name.args)==1 and isinstance(name.args[0],ast.Constant)
            and type(name.args[0].value) is int and 1<=name.args[0].value<=8):
        return None
    return direct_string(timing.keywords[0].value)


def window_title(source):
    try:
        statements=ast.parse(source,mode='exec').body
    except (SyntaxError,ValueError,RecursionError):
        return None
    found=[]
    for stmt in statements:
        if not (isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(dst:=stmt.targets[0],ast.Attribute)
                and dst.attr=='window_title' and isinstance(dst.value,ast.Name) and dst.value.id=='config'):
            continue
        literal=direct_string(stmt.value)
        if literal is None:
            return None
        found.append(literal)
    return found[0] if len(found)==1 else None


def fields_for_shinrai(graph,profile):
    if profile=='window-title':
        verified(len(graph.nodes)>41)
        code=code_field(graph,36,28,('renpy.ast','Python'),'hide')
        verified(window_title(graph.nodes[36].value) is not None)
        return ((36,'shinrai-window-title',code),)
    if profile=='init-window-title':
        verified(len(graph.nodes)>31624)
        code=code_field(graph,31613,31607,('renpy.ast','Python'),'exec')
        owner=31558
        dictionary,entries=exclusive_attrs(graph,owner)
        verified(symbol(graph,owner)==('renpy.ast','Init') and graph.nodes[entries['priority'][0]].value==0
                 and sole_parent(graph,31607,2)==entries['block'][0]
                 and graph.incoming[entries['block'][0]]==[(dictionary,entries['block'][1])]
                 and window_title(graph.nodes[31613].value) is not None)
        return ((31613,'shinrai-window-title',code),)
    verified(profile=='save-slots' and len(graph.nodes)>5700)
    result=[]
    consumers=[]
    for leaf,owner,display in SLOTS:
        code=code_field(graph,leaf,owner,('renpy.sl2.slast','SLPython'),'exec')
        verified(slot_text(graph.nodes[leaf].value) is not None)
        children=sole_parent(graph,owner,0)
        verified(sole_parent(graph,display,2)==children and len(graph.nodes[children].children)==3
                 and symbol(graph,display)==('renpy.sl2.slast','SLDisplayable') and structural_owner(graph,display))
        dictionary,entries=exclusive_attrs(graph,display)
        func=graph.nodes[entries['displayable'][0]]
        row=entries['positional']
        positional=graph.nodes[row[0]]
        verified(func.kind=='global' and func.value==('renpy.text.text','Text') and positional.kind=='list'
                 and len(positional.children)==1 and sole_parent(graph,row[0],row[1])==dictionary)
        expression=positional.children[0]
        verified(sole_parent(graph,expression,0)==row[0])
        consumer=scalar(graph,expression)
        verified(consumer is not None and graph.nodes[consumer].value=='file_text')
        consumers.append(consumer)
        result.append((leaf,'shinrai-save-slot',code))
    references=[i for i,node in enumerate(graph.nodes) if node.kind=='unicode' and 'file_text' in node.value]
    verified(sorted(references)==sorted([*consumers,*(seq[0] for seq in SLOTS)]))
    return tuple(result)
