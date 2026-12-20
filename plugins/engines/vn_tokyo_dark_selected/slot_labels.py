# SPDX-License-Identifier: GPL-3.0-only
"""Exact local string editing for Tokyo Dark's six shared save-slot controls."""

from collections.abc import Mapping
from hashlib import sha256
import json
import unicodedata

from scriptneko.sdk import GameAssetError


DATA_SHA = 'd7f84a1b27a954266a0e8e094cd1adcdfe28dc6448d711e13b7485bd7aaad1a1'
RUNTIME_SHA = 'c159d8610b96c25d76ac752acd5466aba8814083cec3690dc71866f8474a9fcc'
DEFAULT = 'default-slot-display'
LOAD = 'load-slot-display'
STOCK = {
    DEFAULT:'684b45158391866c34d6a00bb28484f8c2bb439d38503d64e1464d19328d5ad7',
    LOAD:'8a6bdb6b18da586fe7f2acbd8f1055533f2cd97a3681b3652bcd712224df45c3',
}
SLOTS = tuple(range(2767,2773))
TEXT = 17
SET_TEXT = 50
COMPARE_TEXT = 65
SHEET = 137
LAYOUT = 136


def require(condition,message):
    if not condition:
        raise GameAssetError('tokyo-dark-slot-label',message)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')


def at(tree,coords):
    for coordinate in coords:
        tree = tree[coordinate]
    return tree


def read_stock(data,runtime):
    require(type(data) is bytes and 0 < len(data) < 16*1024**2 and digest(data)==DATA_SHA,
            'This variant requires the exact original data.js')
    require(type(runtime) is bytes and 0 < len(runtime) < 2*1024**2 and digest(runtime)==RUNTIME_SHA,
            'This variant requires the exact original Construct runtime reference table')
    refs = runtime.decode('utf-8').split('cr.getObjectRefTable = function () { return [',1)[1].split('];',1)[0]
    refs = tuple(piece.strip() for piece in refs.split(','))
    require({i:refs[i] for i in (TEXT,SET_TEXT,COMPARE_TEXT)} == {
        TEXT:'cr.plugins_.Text', SET_TEXT:'cr.plugins_.Text.prototype.acts.SetText',
        COMPARE_TEXT:'cr.plugins_.Text.prototype.cnds.CompareText'}, 'Unexpected Construct text handlers')
    return json.loads(data.decode('utf-8-sig'))


def rows(parsed):
    project = parsed['project']
    require(project[6][SHEET][0]==project[5][LAYOUT][0]==project[5][LAYOUT][4]=='slots',
            'Save-slot layout and event sheet do not match')
    instances = project[5][LAYOUT][6][7][14]
    for index,object_id in enumerate(SLOTS):
        require(project[3][object_id][1]==TEXT and instances[index][1:3]==[object_id,4203+index]
                and instances[index][5][:2]==['',0], 'Save-slot visible text instance changed')
        yield DEFAULT, (16,7,1,6,index), (5,0,1,1), object_id, SET_TEXT
        yield LOAD, (18,7,index,7,0,7,4,6,0), (5,0,1,1), object_id, SET_TEXT
        yield LOAD, (18,7,index,7,2,7,0,5,3), (9,0,1,1), object_id, COMPARE_TEXT


def stock_records(parsed):
    sheet = parsed['project'][6][SHEET][1]
    records = []
    for label,coord,operand,object_id,instruction in rows(parsed):
        row = at(sheet,coord)
        value = at(row,operand)
        require(row[:3]==[object_id,instruction,None] and type(value) is str and digest(value.encode())==STOCK[label],
                'A save-slot literal or its handler has changed')
        records.append((label,coord,operand,value))
    require(len(records)==18, 'Incorrect save-slot route count')
    all_refs = set()
    for index,(_sheet,events) in enumerate(parsed['project'][6]):
        pending = [(events,())]
        while pending:
            node,coords = pending.pop()
            if len(node) in (6,10) and type(node[0]) is int and node[0] in SLOTS and node[2] is None:
                all_refs.add((index,coords))
            if len(node)==6 and node[0]==20 and node[1] in SLOTS:
                raise GameAssetError('tokyo-dark-slot-label','Save-slot text is read by an unknown expression')
            pending.extend((value,(*coords,i)) for i,value in enumerate(node) if type(value) is list)
    require(all_refs=={(SHEET,coord) for _label,coord,_operand,_value in records},
            'Save-slot text has extra writers or readers')
    return sheet,records


def render(data,runtime,replacements):
    shown = read_stock(data,runtime)
    sheet, records = stock_records(shown)
    require(isinstance(replacements,Mapping) and set(replacements)<=STOCK.keys(), 'Unknown save-slot translation key')
    values = {label:value for label,_coord,_operand,value in records}
    for name,text in replacements.items():
        require(type(text) is str and 1<=len(text)<=60 and text==text.strip() and
                all(unicodedata.category(c)[0]!='C' and c not in '<>&' for c in text),
                'A save-slot caption must be short, nonempty plain text')
        values[name] = text
    require(values[DEFAULT].casefold()!=values[LOAD].casefold(), 'Save-slot text states must remain distinct')
    output = data
    for label,coord,operand,_value in records:
        row = at(sheet,coord)
        previous = encode(row)
        at(row,operand[:-1])[operand[-1]] = values[label]
        revised = encode(row)
        require(output.count(previous)==1, 'Save-slot action or comparison cannot be isolated byte-for-byte')
        output = output.replace(previous,revised,1)
    require(json.loads(output.decode('utf-8-sig'))==shown, 'The rebuilt game data tree has unexpected changes')
    return output
