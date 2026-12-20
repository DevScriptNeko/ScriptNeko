# SPDX-License-Identifier: GPL-3.0-only
"""Standalone trial. Explicit literal parts separated from formatting operands."""
from dataclasses import replace
from . import until_then as ink
from . import roster,extended_lines as base,scene_roles,command_lines
from .fragment_lookup import PLANS

CONFIG={'variant':'inkcpp-2021-v0-until-then-fragments-v1'}
ID='vn_inkcpp:until-then-fragments'

def restore(raw,ly,pool,ops,params):
    src=bytearray(raw)
    for i,_,_,_,_,_,ref in params:
        if i>=len(ops) or ops[i].opcode!=ink.STR or ref not in pool:return None
        ink.U32.pack_into(src,ly.code+ops[i].offset+2,ref)
    return bytes(src)

def project(raw,ly,strings,doc,params):
    ops=ly.commands
    prior={s.command:(s,u)for s,u in zip(doc.state[1],doc.units,strict=True)}
    fields={}
    removed=set()
    for i,left,right,origin,kind,scope,ref in params:
        o=ops[i]
        val=strings[o.value]
        original=strings[ref]
        if kind=='hidden':
            if o.offset not in prior or val!=original:return None
            removed.add(o.offset)
            continue
        if left+right>=len(val) or left+right>=len(original):return None
        if val[:left]!=original[:left] or val[len(val)-right:]!=original[len(original)-right:]:return None
        body=val[left:len(val)-right]
        before=original[left:len(original)-right]
        if (not ink.plain(body) or body!=body.strip(' \t')
                or roster.CONTROL.findall(body)!=roster.CONTROL.findall(before)
                or ink.CONTROLS.findall(body)!=ink.CONTROLS.findall(before)):return None
        if kind=='head':
            if o.offset not in prior:return None
            actor=prior[o.offset][1].speaker
        elif kind=='variable':
            actor=None
            if origin!=-1:
                if origin>=len(ops) or ops[origin].opcode!=ink.STR:return None
                label=strings[ops[origin].value]
                if not roster.SAFE_KEY.fullmatch(label):return None
                actor=scope+label
        else:
            if origin>=len(ops) or ops[origin].offset not in prior:return None
            actor=prior[ops[origin].offset][1].speaker
        span=roster.RoleSpan(o.offset,val[:left],val[len(val)-right:],'fragment_'+kind)
        fields[o.offset]=(span,roster.Unit(f'ink-{o.offset:06x}',body,speaker=actor,order=0))
    prior.update(fields)
    units=[]
    spans=[]
    for offset,(s,u) in prior.items():
        if offset in removed:continue
        units.append(replace(u,order=len(units)))
        spans.append(s)
    layout=replace(doc.state[0],commands=ops)
    return replace(doc,raw=raw,format_id=ID,units=tuple(units),state=(layout,tuple(spans)))

class Fragments(base.ExtendedLines):
    format_id=ID
    @staticmethod
    def validate_config(value):
        if not isinstance(value,roster.Mapping) or dict(value)!=CONFIG:
            ink.fail('config','Select the Until Then fragments option')
    def parse(self,raw,value):
        self.validate_config(value)
        ly,pool=ink.parse_layout(raw)
        shim=roster.Document(ID,raw,(),(ly,()))
        old=base.ExtendedLines()
        for token,rows in PLANS.get(command_lines.shape(shim),()):
            prior=restore(raw,ly,pool,ly.commands,rows)
            if prior is None:continue
            try:doc=old.parse(prior,base.CONFIG)
            except ink.FormatError:continue
            result=project(raw,ly,pool,doc,rows)
            if result is not None and scene_roles.signature(result)==token:return result
        return replace(old.parse(raw,base.CONFIG),format_id=ID)

