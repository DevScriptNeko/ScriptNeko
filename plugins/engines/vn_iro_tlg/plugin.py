# SPDX-License-Identifier: GPL-3.0-only
"""FVP NVSG lossless TLG6 layers and vertical animation strips."""
from collections.abc import Mapping
from struct import unpack_from
import re
import numpy as np
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .tlg import require, HEADER, decode, encode

CONFIG = {'variant':'steam-2591380-nvsg-tlg6'}
MAX = 128*1024**2


def parse(raw):
    require(type(raw) is bytes and 75 <= len(raw) <= MAX and raw[:4]==b'hzc1' and
            raw[8:18]==b' \0\0\0NVSG\0\x01' and not any(raw[28:32]+raw[36:44]),
            'Unqualified NVSG metadata.')
    kind,w,h = unpack_from('<3H',raw,18)
    n, = unpack_from('<I',raw,32)
    require((kind==1 and n==0) or (kind==2 and 2 <= n <= 40),'Invalid NVSG frame count.')
    n = n or 1
    require(0 < w <= 8192 and 0 < h <= 8192 and w*h*n*4==unpack_from('<I',raw,4)[0],
            'Inconsistent NVSG size.')
    start = 44
    if raw[44]==100:
        stop = raw.find(b'\0',45,109)
        require(n==1 and stop>45 and re.fullmatch(rb'[A-Za-z0-9_]+',raw[45:stop]),'Invalid layer reference.')
        start = stop+1
    require(raw.startswith(HEADER,start) and unpack_from('<II',raw,start+15)==(w,h*n),
            'NVSG and TLG6 dimensions differ.')
    image = decode(raw[start:])
    if start>44:
        require(valid_mask(image),'Expected an independent binary patch layer.')
    return start,h,n,image


def valid_mask(image):
    alpha = image[:,:,3]
    return not np.any((alpha!=0)&(alpha!=255)) and not np.any(image.view('<u4')[:,:,0][alpha==0])


class LayerCodec:
    api_version,version,can_write,parallel_decode = 1,'1.0.0',True,True
    codec_id = 'vn_iro_tlg:layer'

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'Choose the explicit NVSG TLG6 profile.')

    def decode(self, raw, config):
        self.validate_config(config)
        pos,h,n,image = parse(raw)
        width = image.shape[1]
        views = []
        for i in range(n):
            pixels = image[i*h:(i+1)*h,:,[2,1,0,3]].tobytes()
            png = encode_rgba_png(width,h,pixels)
            views.append(ImageFrame(f'frame-{i:04d}',png,width,h))
        return ImageDocument(self.codec_id,raw,tuple(views))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id == self.codec_id and
                isinstance(replacements,Mapping) and len(replacements)<=40,'Invalid TLG6 edit.')
        raw = document.raw
        pos,h,n,image = parse(raw)
        valid = {f'frame-{i:04d}':i for i in range(n)}
        require(set(replacements)<=valid.keys(),'Unknown TLG6 frame.')
        edited = image.copy()
        for key,png in replacements.items():
            w2,h2,pixels = decode_png_rgba(png)
            require((w2,h2)==(image.shape[1],h),'Preserve the frame dimensions.')
            y = h*valid[key]
            edited[y:y+h] = np.frombuffer(pixels,np.uint8).reshape(h,w2,4)[:,:,[2,1,0,3]]
        if np.array_equal(edited,image):
            return raw
        if pos>44:
            require(valid_mask(edited),'Delta pixels must be opaque or transparent black.')
        result = raw[:pos]+encode(raw[pos:],image,edited)
        require(len(result)<=MAX, 'Layer exceeds archive member limit.')
        return result


def setup(context):
    from .linked import LinkedMessages
    context.register_format(LinkedMessages())
    context.register_image_codec(LayerCodec())
