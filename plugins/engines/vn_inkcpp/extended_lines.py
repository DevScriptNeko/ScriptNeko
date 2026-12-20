# SPDX-License-Identifier: GPL-3.0-only
"""Explicit thought command fields, TV dialogue and selected UI text."""
from dataclasses import replace
from . import command_lines as say
from . import roster, scene_roles
from . import until_then as ink
from .extra_text_lookup import FIELDS

ID='vn_inkcpp:until-then-extended-lines'
CONFIG={'variant':'inkcpp-2021-v0-until-then-extended-lines-v1'}

def projected(doc,shape,binding,command,rows):
    layout,spans=doc.state
    if binding:
        revised=[]
        adjusted=[]
        for unit,span in zip(doc.units,spans,strict=True):
            if span.role=='unresolved_bubble':
                key=span.prefix.partition(':')[0].partition('(')[0].strip()
                if not roster.SAFE_KEY.fullmatch(key):return None
                unit=replace(unit,speaker=binding+key)
                span=replace(span,role='scene_role' if binding.startswith(scene_roles.PREFIX) else 'script_role')
            revised.append(unit)
            adjusted.append(span)
        doc=replace(doc,units=tuple(revised),state=(layout,tuple(adjusted)))
    if command:
        match=[fields for token,fields in say.RULES.get(shape,()) if token==command]
        if len(match)!=1 or any(max(r[0],r[3])>=len(layout.commands) for r in match[0]):return None
        doc=say.select(doc,match[0])
        if doc is None:return None
    used={s.command for s in doc.state[1]}
    units=list(doc.units)
    parts=list(doc.state[1])
    cast=None
    for j,left,right,source,kind,*scope in rows:
        if max(j,source)>=len(layout.commands):return None
        op=layout.commands[j]
        if op.opcode!=ink.STR or op.offset in used:return None
        literal=ink.literal(doc.raw,len(ink.MAGIC)+op.value)[0]
        if left+right>=len(literal):return None
        boundary=len(literal)-right
        body=literal[left:boundary]
        if not scope and not say.allowed(body):return None
        actor=None
        if scope:
            if not ink.plain(body) or body!=body.strip(' '):return None
            if kind=='assembled':
                item=layout.commands[source]
                if item.opcode!=ink.STR:return None
                label=ink.literal(doc.raw,len(ink.MAGIC)+item.value)[0]
            elif kind in ('entry_line','shake_arg','shake_inner','line_variant','line_tail'):
                item=layout.commands[source]
                if item.opcode!=ink.STR:return None
                label=ink.literal(doc.raw,len(ink.MAGIC)+item.value)[0].partition(':')[0].partition('(')[0].strip()
            else:
                label=literal.partition('(')[0].strip()
            if kind in ('subthought','system_call'):
                if scope[0]:return None
            elif kind=='timed_mind':
                if label!=':' or scope[0]:return None
            else:
                if not roster.SAFE_KEY.fullmatch(label):return None
                if scope[0]=='header':
                    if cast is None:cast=roster.roles(doc.raw,layout.commands)[1]
                    if label not in cast:return None
                    actor=roster.ACTOR+cast[label]
                else:actor=scope[0]+label
        elif kind=='broadcast':
            origin=layout.commands[source]
            if origin.opcode!=ink.STR:return None
            raw=ink.literal(doc.raw,len(ink.MAGIC)+origin.value)[0]
            args=raw.split(' ',3)
            if len(args)!=4 or args[:2]!=['$','KLC_say'] or not roster.SAFE_KEY.fullmatch(args[2]):return None
            actor='ink://script-roles/2.5a.TV/'+args[2]
        used.add(op.offset)
        units.append(roster.Unit(f'ink-{op.offset:06x}',body,speaker=actor,order=len(units)))
        parts.append(roster.RoleSpan(op.offset,literal[:left],literal[boundary:],kind if scope else 'cmd_'+kind))
    return replace(doc,units=tuple(units),state=(layout,tuple(parts)))

def protect(doc):
    """Hide template-only parentheses and opening effects surrounding expressions."""
    layout,spans=doc.state
    positions={op.offset:i for i,op in enumerate(layout.commands)}
    units=[]
    fields=[]
    for unit,span in zip(doc.units,spans,strict=True):
        j=positions[span.command]
        if (span.role in ('thought','line') and j+1<len(layout.commands)
            and layout.commands[j+1].opcode in (21,71)
            and (unit.source in ('(','（') or roster.re.fullmatch(r'\[shake rate=\d+ level=\d+\]',unit.source))):
            continue
        units.append(unit if unit.order==len(units) else replace(unit,order=len(units)))
        fields.append(span)
    return replace(doc,units=tuple(units),state=(layout,tuple(fields)))

class ExtendedLines(say.CommandLines):
    format_id=ID
    @staticmethod
    def validate_config(value):
        if not isinstance(value,roster.Mapping) or dict(value)!=CONFIG:
            ink.fail('config','Select the Until Then extended lines variant')

    def parse(self,raw,value):
        self.validate_config(value)
        original=replace(roster.RosterInk().parse(raw,roster.CONFIG),format_id=ID)
        shape=say.shape(original)
        for pin,binding,command,rows in FIELDS.get(shape,()):
            doc=projected(original,shape,binding,command,rows)
            if doc is not None and scene_roles.signature(doc)==pin:
                return protect(doc)
        return protect(replace(say.CommandLines().parse(raw,say.CONFIG),format_id=ID))
