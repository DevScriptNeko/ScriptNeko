# SPDX-License-Identifier: GPL-3.0-only
"""STEINS;GATE 0 legacy DXT1 and mipmapped DXT5 with exact surface selectors."""
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_bc1_rgba, decode_bc3_rgba,
    encode_bc1_indices, encode_bc3_palette_indices, decode_png_rgba, encode_rgba_png,
)
from .dds_bc3 import capture

CONFIG = {'variant':'sg0-12814074-dxt1-and-mipmapped-dxt5-v1'}
HEADERS = frozenset({
    'f0eb2bad9b6065a93c5a25937d58756e17ac86919f5f294b8c1195d2dc3cbcbf',
    'cd795064bc2ef04385f043ede8f3e5b8500361b73952b904f789759960c059dd',
    '9bc79417466b5f7a3ec7ae7f26b5d246e462885404976462f7acb99ffbe914f6',
    '053ed7669a17d0427fc3422852461b68fbb0706bd95f29f65fae9f67b0be5dfe',
    '32f7e6de26506cb29fefbe60e970979a1ec105519666d448a16d67f3e10a4cfc',
    'e6e48600865bd2e799dda3ca5254c85bcfdcfb27a746273aae02dea231804d33',
})


def require(valid):
    if not valid:
        raise GameAssetError('variant', 'Expected exact Steam 12814074 DDS dimensions, mip chain and native headers')


def surfaces(raw):
    require(type(raw) is bytes and 128 < len(raw) < 10*1024**2 and sha256(raw[:128]).hexdigest() in HEADERS)
    h,w,_,_,levels = unpack_from('<5I',raw,12)
    stride = 8 if raw[84:88] == b'DXT1' else 16
    cursor = 128
    views = []
    for level in range(levels or 1):
        width,height = max(1,w>>level), max(1,h>>level)
        size = ((width+3)//4)*((height+3)//4)*stride
        views.append((f'mip-{level:02d}',cursor,cursor+size,width,height))
        cursor += size
    require(cursor == len(raw))
    return views


class ZeroDds:
    codec_id = 'vn_mages_container:sg0-dds-chain'
    version = '1.0.0'
    api_version = 1
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        require(capture(config,1,config=True)==CONFIG)

    def decode(self, raw, config):
        self.validate_config(config)
        frames = []
        decode = decode_bc1_rgba if raw[84:88]==b'DXT1' else decode_bc3_rgba
        for key,start,end,w,h in surfaces(raw):
            frames.append(ImageFrame(key,encode_rgba_png(w,h,decode(raw[start:end],w,h)),w,h))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self, document, replacements, config):
        require(type(document) is ImageDocument and document.codec_id==self.codec_id)
        edits = capture(replacements,12)
        baseline = self.decode(document.raw,config)
        require(baseline==document and set(edits)<={f.frame_id for f in baseline.frames})
        raw = baseline.raw
        output = bytearray(raw)
        encode,decode = ((encode_bc1_indices,decode_bc1_rgba) if raw[84:88]==b'DXT1'
                         else (encode_bc3_palette_indices,decode_bc3_rgba))
        for key,start,end,w,h in surfaces(raw):
            if key not in edits:
                continue
            width,height,pixels = decode_png_rgba(edits[key])
            require((w,h)==(width,height))
            encoded = encode(raw[start:end],w,h,pixels)
            require(len(encoded)==end-start and decode(encoded,w,h)==pixels)
            output[start:end]=encoded
        return bytes(output)

