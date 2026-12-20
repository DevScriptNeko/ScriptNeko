# SPDX-License-Identifier: GPL-3.0-only
"""Read only pinned, quoted say() arguments and qualified literal call sites."""
from dataclasses import replace
from hashlib import sha256
from . import roster, scene_roles
from . import until_then as ink
from .script_roles import ScriptRoles
from .say_lookup import RULES

ID='vn_inkcpp:until-then-command-lines'
CONFIG={'variant':'inkcpp-2021-v0-until-then-command-lines-v1'}

def shape(doc):
    layout=doc.state[0]
    code=bytearray(doc.raw[layout.code:])
    for op in layout.commands:
        if op.opcode==ink.STR:
            code[op.offset+2:op.offset+6]=bytes(4)
    return sha256(code).hexdigest()

def allowed(text):
    return (ink.plain(text) and text==text.strip(' \t') and not text.startswith(('%','$'))
            and not any(ch in text for ch in ('"', '\\')))

def select(doc,rows):
    layout,spans=doc.state
    new=list(doc.units)
    parts=list(spans)
    used={s.command for s in spans}
    cast=None
    for j,left,right,origin,kind,role in rows:
        sender=layout.commands[origin]
        if sender.opcode!=ink.STR:return None
        label=ink.literal(doc.raw,len(ink.MAGIC)+sender.value)[0]
        if label.startswith('$ say'):
            tokens=label.split(' ')
            if len(tokens)<4 or tokens[1] not in ('say','say_timed'):return None
            label=tokens[2]
        if label.startswith('%'):
            if cast is None:cast=roster.roles(doc.raw,layout.commands)[1]
            label=cast.get(label[1:],'')
        if not roster.SAFE_KEY.fullmatch(label):return None
        name=kind+label
        op=layout.commands[j]
        if op.opcode!=ink.STR or op.offset in used:return None
        raw=ink.literal(doc.raw,len(ink.MAGIC)+op.value)[0]
        if left+right>=len(raw):return None
        prefix=raw[:left]
        suffix=raw[len(raw)-right:]
        text=raw[left:len(raw)-right]
        if not allowed(text):return None
        used.add(op.offset)
        new.append(roster.Unit(f'ink-{op.offset:06x}',text,speaker=name,order=len(new)))
        parts.append(roster.RoleSpan(op.offset,prefix,suffix,role))
    return replace(doc,units=tuple(new),state=(layout,tuple(parts)))

class CommandLines(ScriptRoles):
    format_id=ID
    @staticmethod
    def validate_config(value):
        if not isinstance(value,roster.Mapping) or dict(value)!=CONFIG:
            ink.fail('config','Select the Until Then command lines option')
    def parse(self,raw,value):
        self.validate_config(value)
        old=ScriptRoles().parse(raw,scene_roles.CONFIG)
        old=replace(old,format_id=ID)
        if b'$ say' not in raw:return old
        layout=old.state[0]
        for pin,rows in RULES.get(shape(old),()):
            if any(max(row[0],row[3])>=len(layout.commands) for row in rows):continue
            updated=select(old,rows)
            if updated is not None and scene_roles.signature(updated)==pin:
                return updated
        return old
    def render(self,document,replacements,value):
        if type(document) is not roster.Document or not isinstance(replacements,roster.Mapping):
            ink.fail('contract','Original document and bounded edits required')
        snapshot=self.parse(document.raw,value)
        if snapshot!=document or snapshot.state!=document.state:
            ink.fail('snapshot','Command line snapshot changed')
        changed=dict(replacements)
        for u,s in zip(document.units,document.state[1],strict=True):
            if s.role.startswith('cmd_') and u.key in changed:
                target=changed[u.key]
                if not isinstance(target,str) or not allowed(target):
                    ink.fail('literal','Preserve quoted command boundaries')
        return super().render(document,changed,value)

