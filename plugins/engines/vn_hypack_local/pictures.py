# SPDX-License-Identifier: GPL-3.0-only
"""Normalize the size field of 8-bit BMPs only inside the SDK raster adapter."""
from dataclasses import replace
import struct
from scriptneko.sdk import RasterImageCodec,ImageDocument
from .cocotte import require

def canonical(raw,config):
    if (config['format']=='bmp' and type(raw)is bytes and len(raw)>=1078 and raw[:2]==b'BM'
            and raw[14:18]==b'(\0\0\0' and raw[26:34]==b'\1\0\10\0\0\0\0\0'):
        n=struct.unpack_from('<I',raw,2)[0]
        offset=struct.unpack_from('<I',raw,10)[0]
        w,h=struct.unpack_from('<ii',raw,18)
        size=struct.unpack_from('<I',raw,34)[0]
        expected=((w+3)&~3)*abs(h)
        if size==expected+2 and n==offset+size==len(raw):
            return raw[:34]+struct.pack('<I',expected)+raw[38:]
    return raw

class Pictures(RasterImageCodec):
    def decode(self,raw,config):
        self.validate_config(config)
        doc=super().decode(canonical(raw,config),config)
        return replace(doc,raw=raw)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document)is ImageDocument,'Invalid image document')
        raw=document.raw
        normal=canonical(raw,config)
        data=super().encode(replace(document,raw=normal),replacements,config)
        if raw==normal:return data
        require(len(data)==len(raw) and data[-2:]==raw[-2:] and data[:34]==raw[:34],
                'Unexpected BMP header or trailer change')
        return data[:34]+raw[34:38]+data[38:]
