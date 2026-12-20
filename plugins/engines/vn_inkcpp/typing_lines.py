# SPDX-License-Identifier: GPL-3.0-only
"""Keystroke fields in plain dialogue assets. Keep command text and deletion boundaries."""
from dataclasses import replace
from . import fragments as prior,roster,until_then as ink
from . import command_lines
from .typing_scope import REVIEWED
from hashlib import sha256
import re
ID='vn_inkcpp:until-then-typed-lines'
CONFIG={'variant':'inkcpp-2021-v0-until-then-typed-lines-v1'}

def pattern(text):
    if not ink.plain(text) or text!=text.strip(' \t'):return None
    depth=0
    tokens=[]
    i=0
    while i<len(text):
        if text.startswith('[:',i):
            depth+=1
            if depth>16:return None
            tokens.append('[:')
            i+=2
        elif text[i]==']':
            depth-=1
            if depth<0:return None
            tokens.append(']')
            i+=1
        elif text.startswith('[$',i):
            end=text.find(']',i+2)
            if end<0 or '[' in text[i+2:end] or '\\' in text[i+2:end]:return None
            tokens.append(text[i:end+1])
            i=end+1
        elif text[i] in '[\\':return None
        else:
            end=i+1
            while end<len(text) and text[end] not in '[]\\':end+=1
            chunk=text[i:end]
            tokens.append(('text',depth,tuple(roster.CONTROL.findall(chunk))))
            i=end
    return tuple(tokens) if not depth else None

def measure(raw,op):
    return ink.literal(raw,len(ink.MAGIC)+op.value)[0]

def extract(doc):
    layout,spans=doc.state
    ops=layout.commands
    mode,cast,player,_=roster.roles(doc.raw,ops)
    if mode!='chat':return {},set()
    index={o.offset:i for i,o in enumerate(ops)}
    who=roster.ACTOR+cast[player]
    extra={}
    hidden=set()
    for u,s in zip(doc.units,spans,strict=True):
        if s.role!='chat' or u.speaker!=who or '[:' not in u.source:continue
        pos=index[s.command]
        if pos+1<len(ops) and ops[pos+1].opcode==7:
            if pattern(u.source):
                extra[u.key]=(u,replace(s,role='typing_player'))
        elif (u.source=='[:' and
              tuple(o.opcode for o in ops[pos:pos+16])==(0,21,31,0,32,23,22,0,21,31,0,32,23,22,0,7)
              and not any(o.flags for o in ops[pos:pos+16])):
            values=[measure(doc.raw,ops[pos+i]) for i in [3,7,10,14]]
            if (not pattern(u.source+''.join(values)) or not pattern(values[0]) or not pattern(values[2])
                    or values[1]!='[$ start_short "thought_1"]][:'
                    or values[3]!='[$ start_short "thought_2"]]'):continue
            hidden.add(u.key)
            for x,v in [(3,values[0]),(10,values[2])]:
                o=ops[pos+x]
                key=f'ink-{o.offset:06x}'
                extra[key]=(roster.Unit(key,v,speaker=who,order=0),roster.RoleSpan(o.offset,'','','typing_temporary'))
    return extra,hidden

def fingerprint(doc,fields,hidden):
    ly,spans=doc.state
    code=bytearray(doc.raw[ly.code:])
    token=sha256(doc.raw[ly.pool_end:ly.code])
    known={s.command:k for k,(_,s) in fields.items()}
    active={s.command for s,u in zip(spans,doc.units,strict=True) if u.key not in hidden}
    for cmd in ly.commands:
        if cmd.opcode not in (ink.STR,ink.TAG):continue
        if cmd.offset in known:
            u,s=fields[known[cmd.offset]]
            value=(u.speaker,s.prefix,s.suffix,s.role,pattern(u.source))
        elif cmd.offset in active:
            continue
        else:
            value=measure(doc.raw,cmd)
        code[cmd.offset+2:cmd.offset+6]=bytes(4)
        buf=repr((cmd.offset,value)).encode('utf-8')
        token.update(ink.U32.pack(len(buf))+buf)
    for pos in active:code[pos+2:pos+6]=bytes(4)
    token.update(code)
    return token.hexdigest()

class TypedLines:
    api_version=1
    format_id=ID
    version='1.0.0'
    @staticmethod
    def validate_config(value):
        if not isinstance(value,roster.Mapping) or dict(value)!=CONFIG:ink.fail('config','Select the Until Then typing variant')
    def parse(self,raw,value):
        self.validate_config(value)
        old=prior.Fragments().parse(raw,prior.CONFIG)
        result=replace(old,format_id=ID)
        if b'[:' not in raw:return result
        fields,hidden=extract(old)
        if not fields or fingerprint(old,fields,hidden) not in REVIEWED:return result
        current={u.key:(u,s)for u,s in zip(old.units,old.state[1],strict=True) if u.key not in hidden}
        current.update(fields)
        units=tuple(replace(u,order=i)for i,(u,s) in enumerate(current.values()))
        return replace(result,units=units,state=(old.state[0],tuple(s for u,s in current.values())))

    def render(self,document,replacements,value):
        if type(document) is not roster.Document or not isinstance(replacements,roster.Mapping):
            ink.fail('contract','Original document and bounded edits required')
        snapshot=self.parse(document.raw,value)
        if document!=snapshot or document.state!=snapshot.state:
            ink.fail('snapshot','Typing snapshot changed')
        edits=dict(replacements)
        current={u.key:(u,s) for u,s in zip(snapshot.units,snapshot.state[1],strict=True)}
        if edits.keys()-current.keys():ink.fail('key','Unknown typing operand')
        ordinary={}
        pending={}
        for k,t in edits.items():
            u,s=current[k]
            if not s.role.startswith('typing_'):
                ordinary[k]=t
            elif t!=u.source:
                if type(t) is not str or len(t)>ink.MAX_VALUE or pattern(t)!=pattern(u.source):
                    ink.fail('literal','Preserve typing and deletion controls')
                try:payload=(s.prefix+t+s.suffix).encode('utf8')
                except UnicodeError:ink.fail('literal','Expected UTF-8 typing text')
                if len(payload)>ink.MAX_VALUE:ink.fail('limit','Typing field too long')
                pending[s.command]=payload
        raw=document.raw
        if ordinary:
            codec=prior.Fragments()
            raw=codec.render(codec.parse(raw,prior.CONFIG),ordinary,prior.CONFIG)
        if pending:
            ly=ink.parse_layout(raw)[0]
            code=bytearray(raw[ly.code:])
            appended=bytearray()
            for offset,payload in pending.items():
                if len(raw)+len(appended)+len(payload)+1>ink.LIMIT:ink.fail('limit','Typing script too large')
                ink.U32.pack_into(code,offset+2,ly.pool_end-len(ink.MAGIC)+len(appended))
                appended.extend(payload+b'\0')
            raw=b''.join((raw[:ly.pool_end],appended,raw[ly.pool_end:ly.code],code))
        fresh=self.parse(raw,value)
        if fresh.state[1]!=snapshot.state[1] or fresh.units!=tuple(replace(u,source=edits.get(u.key,u.source))for u in snapshot.units):
            ink.fail('verify','Native typing readback mismatch')
        return raw
