# SPDX-License-Identifier: GPL-3.0-only
"""Exact native Unbound uGUI/TMP initial labels; no managed-code execution.

Native MonoScript reference resolution qualifies the three source identities.
Graphic/MaskableGraphic prefix and FontData shape are independently checked
against installed metadata and all 2,081 native component bodies.
"""
from struct import unpack_from
from dataclasses import dataclass
from hashlib import sha256
from scriptneko.sdk import Document, Unit
from .corpse_factory import string
from .corpse_factory_literals import CorpseFactoryLiterals, Cell, Field, pieces, literal, fail

FORMAT='vn_unity_container:unbound-native-initial-ui-literals'
VARIANT='unbound-unity2020-reviewed-ugui-tmp-initial-ui-v1'
TAILS={932:(0,),2386:(408,),1484:(408,)}


@dataclass(frozen=True)
class UiState:
    digest: bytes
    fields: tuple

    def __iter__(self):
        return iter(self.fields)


def parse(raw):
    if type(raw)is not bytes or not 88<=len(raw)<=262144:
        fail('limit','Expected a bounded native Unbound text component')
    file_id,script_id=unpack_from('<iq',raw,16)
    if (raw[12:16]not in(bytes(4),b'\1\0\0\0') or file_id!=1 or script_id not in TAILS):
        fail('variant','Unknown native Unbound UI script identity')
    _,at=string(raw,28,512)
    if (at+56>len(raw) or unpack_from('<I',raw,at+28)[0]not in(0,1)
            or unpack_from('<I',raw,at+48)[0]not in(0,1)
            or unpack_from('<I',raw,at+52)[0]!=0):
        fail('variant','Unknown Graphic fields or nonempty cull-event data')
    at+=56+(56 if script_id==932 else 0)
    start=at
    value,at=string(raw,at,262144)
    if len(raw)-at not in TAILS[script_id]:
        fail('variant','Unknown native Unbound UI suffix')
    runs=pieces(value)
    units,keys=[],[]
    for ordinal,(left,right)in enumerate(runs):
        if not literal(value[left:right]):
            fail('literal','Unknown native Unbound initial-label scalar')
        key=f'initial-text-run-{ordinal:03d}'
        keys.append(key);units.append(Unit(key,value[left:right],order=ordinal))
    fields=(Field(Cell(start,at,value),runs,tuple(keys)),)if keys else ()
    return Document(FORMAT,raw,tuple(units),UiState(sha256(raw).digest(),fields))


class UnboundInitialUi(CorpseFactoryLiterals):
    format_id=FORMAT
    variant=VARIANT
    _parse=staticmethod(parse)
