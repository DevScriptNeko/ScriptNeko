# SPDX-License-Identifier: GPL-3.0-only
"""Isolated native Manual variant, with both nil cells immutable."""
from dataclasses import replace
from hashlib import sha256
from . import binary
from .somnium2_mixed import NativeMap
from .somnium2_literal_map import Somnium2LiteralMap, CONFIG, KEY
from .linked_text import BASE
from scriptneko.sdk import Document,FormatError
from .typed_candidate import Candidate

ORDER='4425621ab0969a0a2437b43a884156f6ad660a3eb647eff875d5c6dea5f27caf'
NILS=frozenset(('012_500','012_501'))
ID='vn_somnium2_typed:somnium2-manual-immutable-nils-private'
def check(ok):
    if not ok:raise FormatError('variant','The captured Manual layout is required')

def exchange(raw,to_native):
    try:
        data=binary.unpack(raw)
        reader=binary.Reader(data)
        check(reader.size(reader.marker(),128,128,143,{222:2,223:4})==47)
        names=[]
        slots=[]
        for i in range(47):
            key=reader.string()
            names.append(key)
            if key in NILS:
                slots.append(reader.pos)
                check(reader.marker()==(160 if to_native else 192))
            else:reader.string()
        check(reader.pos==len(data) and len(slots)==2 and sha256('\n'.join(names).encode()).hexdigest()==ORDER)
        view=bytearray(data)
        for pos in slots:view[pos]=192 if to_native else 160
        return binary.pack_literal(bytes(view))
    except binary.Refused as error:raise FormatError('variant','Wrong bounded Manual map') from error

def read(raw):
    shadow=Somnium2LiteralMap().parse(exchange(raw,False),CONFIG)
    check(len(shadow.units)==33 and not NILS.intersection(dict(shadow.state.entries).values()))
    return replace(shadow,raw=raw,format_id=ID)

class WithManual(NativeMap):
    def parse(self,raw,config):
        check(dict(config)==BASE)
        try:return super().parse(raw,config)
        except FormatError:return read(raw)

    def render(self,document,replacements,config):
        if document.format_id!=ID:return super().render(document,replacements,config)
        check(dict(config)==BASE and type(document)is Document)
        snapshot=read(document.raw)
        check(snapshot==document and snapshot.state==document.state)
        codec=Somnium2LiteralMap()
        shadow=codec.parse(exchange(document.raw,False),CONFIG)
        payload=codec.render(shadow,replacements,CONFIG)
        if payload==shadow.raw:return document.raw
        native=exchange(payload,True)
        check(binary.unpack(exchange(native,False))==binary.unpack(payload))
        check(read(native).units==codec.parse(payload,CONFIG).units)
        return native

class WithManualPackage(Candidate):
    codec_id='vn_somnium2_typed:typed-native-actors'
    def __init__(self,check=lambda:None):
        super().__init__(check)
        self.format.base=WithManual()

