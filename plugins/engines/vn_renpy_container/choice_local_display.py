# SPDX-License-Identifier: GPL-3.0-only
"""Keep Sona choice identity intact while replacing one guarded button caption expression."""
from ast import Attribute, Call, IfExp, literal_eval, parse
from collections.abc import Mapping
from hashlib import sha256
import struct
import unicodedata
import zlib

from .compiled import _RPC2, _frame
from .compiled_graph import parse_graph
from .sona_krkr_dialogue import FRAME, exact_class, unicode_instruction
from scriptneko.sdk import FormatError

ARCHIVE = 'game/scenario.rpa'
SCREEN = 'screens/choice.rpyc'
NODE = 359
STOCK_EXPRESSION = 'item.caption'
PAYLOAD_STRUCTURE_SHA = '15df34cd7e9f111bfa96ce805e9ec32aa4a12a2d258bcf49d8eca7ec5fc2bf9f'
STOCK_SHA = '46ec5097db68b8867999f18a8ebd457f40df744b63c4b927f244af2acf280269'
PROTECTED = ((284,'item.action'),(332,'SetVariable("selected_choice", i), item.action'),
             (380,'item.caption'),(428,'item.action'),(442,'item.caption'))
# Predicate only checks fields of the original action; the lookup never mutates one.
PREDICATE = ('isinstance(item.action, renpy.ui.ChoiceReturn) and isinstance(item.action.value, tuple) '
             'and len(item.action.value) == 2 and isinstance(item.action.value[0], basestring) '
             'and isinstance(item.action.value[1], basestring)')


def scope(valid):
    if not valid:
        raise FormatError('choice_scope','The exact selectable caption slot or native action boundary changed')


def safe_text(value,limit):
    return (type(value) is str and 0<len(value)<=limit and value==value.strip()
            and not any(char in '[]{}<>^\\' or unicodedata.category(char).startswith('C') for char in value))


def string(value):
    return 'u'+ascii(value)


def expression(captions):
    if not isinstance(captions,Mapping) or len(captions)>36:
        raise FormatError('choice_target','A screen-local map must contain only bounded choice translations')
    if not captions:
        return STOCK_EXPRESSION
    rows = []
    for identity,target in captions.items():
        if not isinstance(identity,tuple) or len(identity)!=2 or not safe_text(identity[0],160):
            raise FormatError('choice_target','A caption key must have the original text and destination')
        destination = identity[1]
        if (not isinstance(destination,tuple) or len(destination)!=2
                or not all(safe_text(part,160) for part in destination) or not safe_text(target,240)):
            raise FormatError('choice_control','Expected a plain display string and an exact native destination')
        caption = string(identity[0])
        storage,label = map(string,destination)
        rows.append(f'({caption},({storage},{label})):{string(target)}')
    literal = '{'+','.join(rows)+'}'
    return '('+literal+'.get((item.caption,item.action.value),item.caption) if '+PREDICATE+' else item.caption)'


def read_expression(text):
    if text==STOCK_EXPRESSION:
        return {}
    if len(text)>64*1024:
        raise FormatError('choice_scope','The exact caption mapping exceeds its limit')
    try:
        tree = parse(text,mode='eval').body
        scope(isinstance(tree,IfExp) and isinstance(tree.body,Call) and isinstance(tree.body.func,Attribute)
              and tree.body.func.attr=='get')
        projected = literal_eval(tree.body.func.value)
    except (SyntaxError, ValueError, TypeError) as error:
        raise FormatError('choice_scope','The caption mapping is not a fixed literal projection') from error
    scope(expression(projected)==text)
    return projected


def slot(raw):
    frame = _frame(raw,FRAME)
    graph = parse_graph(frame.payload,symbolic_items=True)
    n = graph.nodes
    scope(len(n)>461 and n[302].kind=='newobj' and n[n[302].children[0]].value==('renpy.sl2.slast','SLDisplayable')
          and n[302].state==303 and n[303].children[8:14]==[161,355,163,356,165,357]
          and n[161].value==b'unique' and n[163].value==b'displayable'
          and n[356].value==('renpy.ui','_textbutton') and n[130].value==b'positional'
          and n[303].children[14:16]==[130,358] and n[358].kind=='list' and n[358].children==[363])
    opt = n[NODE]
    scope(exact_class(graph,n[363],'PyExpr') and n[363].children[1]==362
          and n[362].children[0]==NODE
          and graph.incoming[358]==[(303,15)] and graph.incoming[363]==[(358,0)]
          and graph.incoming[362]==[(363,1)] and graph.incoming[NODE]==[(362,0)]
          and opt.kind=='unicode' and frame.payload[opt.start:opt.start+1]==b'X'
          and all(n[node].value==value for node,value in PROTECTED))
    return frame,opt


def structure(raw):
    frame,opt = slot(raw)
    return sha256(frame.inactive+frame.payload[:opt.start]+unicode_instruction(STOCK_EXPRESSION)
                  +frame.payload[opt.stop:]+frame.trailer).hexdigest()


def inspect_screen(raw, eligible):
    scope(structure(raw)==PAYLOAD_STRUCTURE_SHA)
    _,opt = slot(raw)
    projected=read_expression(opt.value)
    if not projected.keys()<=eligible.keys():
        raise FormatError('choice_scope','A display mapping contains another native choice')
    if not projected:
        scope(sha256(raw).hexdigest()==STOCK_SHA)
    return projected


def write_screen(raw, eligible, captions):
    scope(sha256(raw).hexdigest()==STOCK_SHA)
    scope(not inspect_screen(raw,eligible))
    if not isinstance(captions,Mapping) or not captions.keys()<=eligible.keys():
        raise FormatError('choice_target','The selected choice is outside the pinned original branch table')
    changes = {identity:value for identity,value in captions.items() if value!=eligible[identity]}
    projected=changes
    if not changes:
        return raw
    frame,opt=slot(raw)
    encoded = unicode_instruction(expression(projected))
    payload=frame.payload[:opt.start]+encoded+frame.payload[opt.stop:]
    active=zlib.compress(payload,9)
    header=(_RPC2+struct.pack('<III',1,46,len(frame.inactive))
            +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12))
    modified=header+frame.inactive+active+frame.trailer
    scope(inspect_screen(modified,eligible)==projected)
    return modified
