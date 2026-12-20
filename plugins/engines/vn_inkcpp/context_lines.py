# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed selector context and message operands. The parent projection sees unchanged selector operands."""
from dataclasses import replace
import re
from . import until_then as ink, selector_lines as base, roster, command_lines, scene_roles
from .context_scope import PLANS

ID='vn_inkcpp:until-then-context-lines'
CONFIG={'variant':'inkcpp-2021-v0-until-then-context-lines-v1'}

def safe_message(v):
    return not any(x in v for x in ('"', '\\', '%', '$', '[', ']', '{', '}', '<', '>'))

def checked(v):
    return (isinstance(v,str) and ink.plain(v) and v==v.strip(' \t') and not v.startswith('$')
            and any(c.isalnum() for c in roster.CONTROL.sub('',v)))

def matches(before,after):
    return (checked(after) and roster.CONTROL.findall(before)==roster.CONTROL.findall(after)
            and ink.CONTROLS.findall(before)==ink.CONTROLS.findall(after))

def build(raw,layout,strings):
    shim=roster.Document(ID,raw,(),(layout,()))
    commands=layout.commands
    parent=base.SelectorLines()
    for token,plan in PLANS.get(command_lines.shape(shim),()):
        restored=bytearray(raw)
        for i,ref,*_ in plan:
            if i>=len(commands) or commands[i].opcode!=ink.STR or ref not in strings:break
            ink.U32.pack_into(restored,layout.code+commands[i].offset+2,ref)
        else:
            try:old=parent.parse(bytes(restored),base.CONFIG)
            except ink.FormatError:continue
            if scene_roles.signature(old)!=token:continue
            mode,cast,player,pictures=roster.roles(raw,commands)
            if mode not in ('dialogue','chat'):continue
            units=list(old.units)
            spans=list(old.state[1])
            for i,ref,left,right,origin,scope,kind in plan:
                cmd=commands[i]
                actor=None
                if scope:
                    label=strings[commands[origin].value]
                    if scope=='header':
                        label=label.partition(':')[0].partition('(')[0].strip()
                        if label not in cast:ink.fail('header','Unknown dialogue key')
                        actor=roster.ACTOR+cast[label]
                    else:
                        label=label.partition(':')[0].partition('(')[0].strip()
                        if not roster.SAFE_KEY.fullmatch(label):ink.fail('header','Invalid speaker')
                        if scope=='characters' and roster.key_pin(label) not in roster.BUBBLES:ink.fail('header','Unknown actor')
                        actor=(roster.ACTOR if scope=='characters' else 'ink://scene-roles/'+scope+'/')+label
                original=strings[ref]
                v=strings[cmd.value]
                body=v[left:len(v)-right]
                if kind=='toast' and body!=original[left:len(original)-right]:
                    if not (body.startswith('"') and body.endswith('"') and len(body)>2):ink.fail('literal','Expected one quoted notification')
                    body=body[1:-1]
                    if not safe_message(body):ink.fail('literal','Unsafe notification')
                if (v[:left]!=original[:left] or v[len(v)-right:]!=original[len(original)-right:]
                        or not matches(original[left:len(original)-right],body)):
                    ink.fail('literal','Invalid context controls or spacing')
                spans.append(roster.RoleSpan(cmd.offset,v[:left],v[len(v)-right:],'context_'+kind))
                units.append(roster.Unit(f'ink-{cmd.offset:06x}',body,speaker=actor,order=len(units)))
            state=replace(old.state[0],commands=commands),tuple(spans)
            return replace(old,raw=raw,format_id=ID,units=tuple(units),state=state),old
    old=parent.parse(raw,base.CONFIG)
    return replace(old,format_id=ID),old

class ContextLines:
    api_version=1
    format_id=ID
    version='1.0.0'
    @staticmethod
    def validate_config(value):
        if not isinstance(value,roster.Mapping) or dict(value)!=CONFIG:ink.fail('config','Select the Until Then selector variant')

    def parse(self,raw,value):
        self.validate_config(value)
        return build(raw,*ink.parse_layout(raw))[0]

    def render(self,document,replacements,value):
        self.validate_config(value)
        if type(document) is not roster.Document or not isinstance(replacements,roster.Mapping):
            ink.fail('contract','Original selector document and bounded edits required')
        snapshot,old=build(document.raw,*ink.parse_layout(document.raw))
        if document!=snapshot or document.state!=snapshot.state:ink.fail('snapshot','Selector snapshot changed')
        edits=dict(replacements)
        current={u.key:(u,s) for u,s in zip(snapshot.units,snapshot.state[1],strict=True)}
        if edits.keys()-current.keys():ink.fail('key','Unknown selector operand')
        ordinary={}
        pending={}
        refs={}
        original={x.offset:x.value for x in snapshot.state[0].commands}
        for k,(u,s) in current.items():
            t=edits.get(k,u.source)
            if not s.role.startswith('context_'):
                if k in edits:ordinary[k]=t
                continue
            if type(t) is not str or not matches(u.source,t):ink.fail('literal','Preserve selector controls')
            if t==u.source:
                refs[s.command]=original[s.command]
                continue
            if s.role=='context_toast':
                if not safe_message(t):ink.fail('literal','Unsafe notification')
                t='"'+t+'"'
            try:payload=(s.prefix+t+s.suffix).encode('utf8')
            except UnicodeError:ink.fail('literal','Expected UTF-8 selector text')
            if len(payload)>ink.MAX_VALUE:ink.fail('limit','Selector field too long')
            pending[s.command]=payload
        raw=base.SelectorLines().render(old,ordinary,base.CONFIG) if ordinary else old.raw
        if refs or pending:
            ly=ink.parse_layout(raw)[0]
            if not raw.startswith(old.raw[:old.state[0].pool_end]):ink.fail('verify','Underlying string pool changed')
            code=bytearray(raw[ly.code:])
            appended=bytearray()
            for offset,ref in refs.items():ink.U32.pack_into(code,offset+2,ref)
            for offset,payload in pending.items():
                if len(raw)+len(appended)+len(payload)+1>ink.LIMIT:ink.fail('limit','Selector script too large')
                ink.U32.pack_into(code,offset+2,ly.pool_end-len(ink.MAGIC)+len(appended))
                appended.extend(payload+b'\0')
            raw=b''.join((raw[:ly.pool_end],appended,raw[ly.pool_end:ly.code],code))
        fresh=self.parse(raw,value)
        if fresh.state[1]!=snapshot.state[1] or fresh.units!=tuple(replace(u,source=edits.get(u.key,u.source))for u in snapshot.units):
            ink.fail('verify','Native selector readback mismatch')
        return raw
