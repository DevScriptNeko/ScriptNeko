# SPDX-License-Identifier: GPL-3.0-only
"""Exact Gahkthun wait-only continuations with authored display-name links."""

from dataclasses import replace

from . import gsc


CONFIG = {'variant': gsc.private_font.VARIANT}


def instructions(raw, table):
    position = gsc.HEADER.size
    while position < table:
        opcode, = gsc.U16.unpack_from(raw,position)
        family = opcode & 0xf000
        size = (4 if family == 0xf000 else 6) if family else gsc.OPERANDS[opcode]
        if opcode in (3,4,5,13,81,82,200):
            arguments=tuple(gsc.scalar(raw,index) for index in range(position+2,position+size-1,4))
        else:
            arguments=()
        yield position,opcode,arguments
        position+=2+size


def local_destination_offsets(raw, state, code):
    _,_,_,_,_,blocks,words,labels,name_size=gsc.HEADER.unpack_from(raw)
    table=state.tail+blocks+2*words
    names=raw[table+2*labels:]
    targets={gsc.HEADER.size+args[0] for _,op,args in code if op in (3,4,5,200)}
    addresses={at for at,_,_ in code}
    for slot in range(4,labels,4):
        position=gsc.scalar(raw,table+slot)
        if not 0<=position<name_size or names.find(b'\x00',position)<position:
            gsc.fail('layout','GSC named entry uses an invalid name position')
        if names[position]:
            target=gsc.HEADER.size+gsc.scalar(raw,table+labels+slot)
            if target not in addresses:
                gsc.fail('layout','GSC named entry is outside its instruction boundaries')
            targets.add(target)
    return targets


def proven_links(raw, base):
    code=tuple(instructions(raw,base.state.table))
    destinations=local_destination_offsets(raw,base.state,code)
    units={int(unit.key[4:],16)+gsc.HEADER.size:unit for unit in base.units}
    links={}
    for a,b,c in zip(code,code[1:],code[2:]):
        if (a[1],b[1],c[1])!=(81,13,82) or a[2][0]!=0 or c[2][:4]!=(0,0,0,0):
            continue
        origin=units.get(a[0])
        continuation=units.get(c[0])
        if origin is None or continuation is None or not origin.speaker or not 0<b[2][0]<64:
            continue
        if b[0] in destinations or c[0] in destinations:
            continue
        links[continuation.key]=origin
    return links


class ExactWaitSpeakerGsc(gsc.LiarGsc):
    format_id = 'vn_liar_plain:gahkthun-wait-source-speakers'

    @staticmethod
    def validate_config(value):
        gsc.LiarGsc.validate_config(value)
        if dict(value)!=CONFIG:
            gsc.fail('config','Select the exact Gahkthun installed glyph and wait-continuation recipe')

    def parse(self, raw, config):
        base=super().parse(raw,config)
        links=proven_links(raw,base)
        return replace(base,format_id=self.format_id,
            units=tuple(replace(unit,speaker=links[unit.key].speaker) if unit.key in links else unit for unit in base.units))
