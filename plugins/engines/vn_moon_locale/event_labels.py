# SPDX-License-Identifier: GPL-3.0-only
"""Editable choice labels and inventory text in the plain To the Moon locale."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Unit
from .dialogue import Literal, MoonDialogue, Reader, VARIANT, fail, good_text


FORMAT = 'vn_moon_locale:dialogue-choices-inventory'
LABEL_VARIANT = 'moon-locale-events-choices-items-v1'


def walk(node):
    yield node
    if node.tag==ord('['):
        for child in node.value:
            yield from walk(child)
    elif node.tag in b'{oI':
        head,values = node.value
        if head:
            yield from walk(head)
        for child in values.values():
            yield from walk(child)


def string(cell):
    ascii_only = False
    if cell.tag==ord('I'):
        cell,flags = cell.value
        if set(flags)!={b'E'} or flags[b'E'].tag not in b'TF':
            fail('variant','The selected locale label has an unsupported string flag')
        ascii_only = flags[b'E'].tag==ord('F')
    if cell.tag!=ord('"'):
        fail('variant','The selected locale label is not a native string')
    try:
        value = cell.value.decode('ascii' if ascii_only else 'utf8','strict')
    except UnicodeError as error:
        fail('encoding',f'Locale label has an invalid native encoding: {error.reason}')
    return cell,value,ascii_only


def add_literal(units,literals,key,field):
    node,text,ascii_only = field
    content = text.strip()
    if not good_text(content) or not any(char.isalnum() for char in content):
        return
    start = len(text)-len(text.lstrip())
    end = len(text.rstrip())
    fragments = ((key,len(text[:start].encode('utf8')),len(text[:end].encode('utf8'))),)
    units.append(Unit(key,content,order=len(units)))
    literals.append(Literal(node.start,node.end,node.value,ascii_only,fragments))


class MoonDialogueCommands(MoonDialogue):
    format_id = FORMAT

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':LABEL_VARIANT}:
            fail('config','Select the native To the Moon choice and inventory variant')

    def parse(self,raw,config):
        self.validate_config(config)
        baseline = MoonDialogue().parse(raw,{'variant':VARIANT})
        reader = Reader(raw)
        root = reader.node()
        all_refs = Counter(node.value for node in walk(root) if node.tag==ord('@'))
        units,literals = list(baseline.units),list(baseline.state)
        option_fields,branches = {},Counter()
        sequence = 0
        for group in (b'map_data_ary',b'ce_data_ary'):
            for entry in walk(root.value[1][group]):
                if entry.tag!=ord('o') or entry.value[0].value!=b'RPG::EventCommand':
                    continue
                fields = entry.value[1]
                code = fields[b'@code'].value
                if code not in (102,402):
                    continue
                params = fields[b'@parameters']
                if params.tag!=ord('[') or len(params.value)!=2:
                    fail('variant','Unsupported native choice parameter layout')
                first,second = params.value
                if code==102:
                    if first.tag!=ord('[') or second.tag!=ord('i') or not 1<=len(first.value)<=8:
                        fail('variant','Unsupported native choice menu layout')
                    sequence += 1
                    for ordinal,cell in enumerate(first.value):
                        field = string(cell)
                        identity = (ordinal,field[0].object_id)
                        if field[0].object_id<0 or identity in option_fields:
                            fail('reference','Native choices repeat an unsupported label object')
                        option_fields[identity] = (f'choice-{sequence:04d}-{ordinal}',field)
                else:
                    if first.tag!=ord('i') or second.tag!=ord('@'):
                        fail('variant','Unsupported native choice branch layout')
                    branches[first.value,second.value]+=1
        if set(option_fields)!=set(branches) or any(row!=1 for row in branches.values()):
            fail('reference','Native choice references do not match every separate option')
        if len({object_id for _,object_id in option_fields})!=len(option_fields):
            fail('reference','A native choice object is shared by more than one label')
        for (_,object_id),(key,field) in option_fields.items():
            if all_refs[object_id]!=1:
                fail('reference','A native choice label has references outside its own branch')
            add_literal(units,literals,key,field)

        for slot,item in enumerate(root.value[1][b'items'].value):
            if item.tag==ord('0'):
                continue
            if item.tag!=ord('o') or item.value[0].value!=b'RPG::Item':
                fail('variant','Unsupported native inventory entry')
            fields = item.value[1]
            if fields[b'@id'].tag!=ord('i') or fields[b'@id'].value!=slot:
                fail('reference','Native inventory entry does not match its stored ID')
            for key,member in (('name',b'@name'),('description',b'@description')):
                field = string(fields[member])
                if not all_refs[field[0].object_id]:
                    add_literal(units,literals,f'item-{slot:04d}-{key}',field)
        literals.sort(key=lambda row:row.start)
        if any(left.end>right.start for left,right in zip(literals,literals[1:])):
            fail('reference','Native editable locale spans overlap')
        return replace(baseline,format_id=FORMAT,units=tuple(units),state=tuple(literals))
