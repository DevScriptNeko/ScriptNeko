# SPDX-License-Identifier: GPL-3.0-only
"""Separate technical scene roles, without upgrading them to cast names."""
from dataclasses import replace
from hashlib import sha256
from . import until_then as ink
from . import roster
from .scene_scope import APPROVED
CONFIG={'variant':'inkcpp-2021-v0-until-then-local-roles-v1'}
ID='vn_inkcpp:until-then-local-roles'
PREFIX='ink://scene-roles/'

def signature(doc):
    """Match exact native script structure before and after append-only translations."""
    layout,spans=doc.state
    code=bytearray(doc.raw[layout.code:])
    editable={s.command:s for s in spans}
    fingerprint=sha256(b'SN Ink Scene 1\0')
    fingerprint.update(doc.raw[layout.pool_end:layout.code])
    for c in layout.commands:
        if c.opcode not in (ink.STR,ink.TAG):continue
        fingerprint.update(ink.U32.pack(c.offset))
        if c.offset in editable:
            span=editable[c.offset]
            code[c.offset+2:c.offset+6]=bytes(4)
            fields=(span.role,span.prefix,span.suffix)
        else:
            fields=('protected',ink.literal(doc.raw,len(ink.MAGIC)+c.value)[0])
        for item in fields:
            raw=item.encode('utf8')
            fingerprint.update(ink.U32.pack(len(raw)))
            fingerprint.update(raw)
    fingerprint.update(code)
    return fingerprint.hexdigest()

class LocalRoles(roster.RosterInk):
    format_id=ID
    @staticmethod
    def validate_config(value):
        if not isinstance(value,roster.Mapping) or dict(value)!=CONFIG:
            ink.fail('config','Select the Until Then local scene role option')
    def parse(self,raw,value):
        self.validate_config(value)
        doc=roster.RosterInk().parse(raw,roster.CONFIG)
        layout,spans=doc.state
        if not any(s.role=='unresolved_bubble' for s in spans):
            return replace(doc,format_id=ID)
        scene=APPROVED.get(signature(doc))
        if not scene:return replace(doc,format_id=ID)
        units=[]
        marked=[]
        for unit,span in zip(doc.units,spans,strict=True):
            if span.role=='unresolved_bubble':
                key=span.prefix.partition(':')[0].partition('(')[0].strip()
                if not roster.SAFE_KEY.fullmatch(key) or unit.speaker is not None:
                    ink.fail('header','Invalid local scene role')
                unit=replace(unit,speaker=PREFIX+scene+'/'+key)
                span=replace(span,role='scene_role')
            units.append(unit)
            marked.append(span)
        return replace(doc,format_id=ID,units=tuple(units),state=(layout,tuple(marked)))

