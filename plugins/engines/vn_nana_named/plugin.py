# SPDX-License-Identifier: GPL-3.0-only
"""Explicit Silky name-call argument in the current indexed message only."""
from dataclasses import replace
from hashlib import sha256
import re
from plugins.vn_silky_nana import plugin as base

SETTING={'variant':'nano-fixed-en-explicit-name-v1'}
# The name-call debug anchor carries the routine, source unit and line ID.
ANCHOR=b'\x33name\0\x33main.inc\0\x32'+(188).to_bytes(4,'big')+b'\xfe\xfc\xfd\x33'
CALL_DIGEST='affe08a99b617b64bf4d5baaae88f7cc31bd9185e2c387a5e5b564d98c9a54e8'
LABEL=re.compile(rb'[A-Za-z0-9?&()\\-]{1,60}')

class NamedScenario(base.Scenario):
    format_id='vn_nana_named:fixed-en'

    def validate_config(self,config):
        base.english(config==SETTING)

    def parse(self,raw,config):
        doc=super().parse(raw,config)
        count,extra=base.struct.unpack_from('<II',raw)
        start=8+4*(count+extra)
        units=[]
        for u,(position,width) in zip(doc.units,doc.state,strict=True):
            ordinal=int(u.key.split('-')[1])
            offset=start+base.struct.unpack_from('<I',raw,8+ordinal*4)[0]
            prefix=raw[offset+5:position]
            speaker=None
            if prefix.startswith((b'\x33vo\0',b'\x33name\0')):
                base.english(prefix.count(ANCHOR)==1)
                argument=prefix.split(ANCHOR,1)[1]
                name=argument.split(b'\0',1)[0]
                call=argument[len(name):len(name)+42]
                base.english(LABEL.fullmatch(name) and sha256(call).hexdigest()==CALL_DIGEST)
                if name!=b'???':
                    speaker=name.decode('ascii')
            units.append(replace(u,speaker=speaker))
        return replace(doc,units=tuple(units))

def setup(context):
    context.register_format(NamedScenario())
    from .indexed import IndexedScenario
    from .layers import IndexedArchive, Layer
    context.register_format(IndexedScenario())
    context.register_image_codec(Layer())
    context.register_archive_codec(IndexedArchive())
