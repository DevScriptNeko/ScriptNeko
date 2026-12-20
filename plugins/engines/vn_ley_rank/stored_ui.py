# SPDX-License-Identifier: GPL-3.0-only
"""Narrow, byte-preserving adapters for the two exact Ley-Line UI archives."""
from collections.abc import Mapping
from hashlib import sha256
from itertools import accumulate
from PIL import Image
from scriptneko.sdk import GameAssetError, ImageFrame, ImageDocument, encode_rgba_png, decode_png_rgba

# A format is accepted only with its original header, byte length and slot name.
LAYOUTS = {'ANOTHER_OTHER02.PGD': (768,
                         264,
                         'ge0',
                         811048,
                         'f94c8a772ea0a64e8df7fe374e8ef244faa10d14eadb1c483d24f0ff126a5492'),
 'ANOTHER_OTHER03.PGD': (768,
                         264,
                         'ge0',
                         811048,
                         '620812260f5fce162d9016c744218c69444fa8726473702bb1ee3c2e85e0ae30'),
 'ANOTHER_OTHER04.PGD': (768,
                         264,
                         'ge0',
                         811048,
                         '2609fc990ced552665e2fdd422a61e91f07fb7357f386100c734d3f9885cfba4'),
 'ANOTHER_OTHER05.PGD': (768,
                         264,
                         'ge0',
                         811048,
                         '315edc2f0e003675ef73c63e3b6465a0061100d1ad86c773bb9508575fe90c06'),
 'ANOTHER_USIO02.TGA': (736,
                        544,
                        'tga',
                        1201170,
                        '4f003ca13a023b15fd5b07c7cf3bde31f78555a6b65306e0786af04752601151'),
 'CG_THUMBNAIL01.PGD': (1120,
                        496,
                        'ge3',
                        4723032,
                        'b00b625afba8682e8253848c40914af6619d5a62a825f3729cafa8cfe4440ce3'),
 'CG_THUMBNAIL03.PGD': (1120,
                        496,
                        'ge3',
                        4723032,
                        'b00b625afba8682e8253848c40914af6619d5a62a825f3729cafa8cfe4440ce3'),
 'CG_THUMBNAIL04.PGD': (1120,
                        496,
                        'ge3',
                        4723032,
                        'b00b625afba8682e8253848c40914af6619d5a62a825f3729cafa8cfe4440ce3'),
 'SOUND_LAYOUT.PGD': (1280,
                      720,
                      'ge0',
                      3686440,
                      '26714f086a7f25428110b6a8dbd966582615e21355e0b5315ac0977b9d60ee0a')}


def check(condition):
    if not condition:
        raise GameAssetError('variant', 'Expected the exact stored Ley-Line interface image layout')


def delta(left, right):
    return (left - right) & 255


def literal_read(data):
    # Every GE3 group contains eight one-byte literals and a zero flag.
    check(len(data) == 4722992 and data[-1] == 0 and not any(data[:-1:17]))
    body = bytearray(2222584)
    for k in range(8):
        check(data[1+2*k:-1:17] == bytes([1]) * (len(body)//8))
        body[k::8] = data[2+2*k:-1:17]
    check(body[:504] == bytes.fromhex('070020006004f001') + bytes([1])*496)
    out = bytearray(len(body)-504)
    for start in range(0,len(out),4480):
        for c in range(4):
            out[start+c:start+4480:4] = bytes(accumulate(body[504+start+c:504+start+4480:4],delta))
    return bytes(out)


def literal_write(original, pixels):
    payload = bytearray(bytes.fromhex('070020006004f001') + bytes([1])*496)
    for start in range(0,len(pixels),4480):
        payload.extend(pixels[start:start+4])
        payload.extend(map(delta,pixels[start:start+4476],pixels[start+4:start+4480]))
    result = bytearray(original)
    for k in range(8):
        result[2+2*k:-1:17] = payload[k::8]
    return bytes(result)


class StoredUi:
    api_version = 1
    codec_id = 'vn_ley_rank:stored-ui'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        check(isinstance(config, Mapping) and set(config)=={'slot'}
              and type(config['slot']) is str and config['slot'] in LAYOUTS)

    def decode(self, raw, config):
        self.validate_config(config)
        width,height,kind,size,pin = LAYOUTS[config['slot']]
        off = 18 if kind=='tga' else 40
        check(type(raw) is bytes and len(raw)==size and sha256(raw[:off]).hexdigest()==pin)
        data = raw[off:]
        if kind=='ge3':
            data = literal_read(data)
        if kind=='tga':
            mode,order,orientation = 'RGB','BGR',-1
        else:
            mode,order,orientation = 'RGBA','BGRA',1
        check(len(data)==width*height*len(mode))
        with Image.frombytes(mode,(width,height),data,'raw',order,0,orientation) as im:
            with im.convert('RGBA') as rgba:
                png=encode_rgba_png(width,height,rgba.tobytes())
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',png,width,height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        check(type(document) is ImageDocument and isinstance(replacements, Mapping)
              and set(replacements)<={'image'} and document==self.decode(document.raw,config))
        if not replacements:
            return document.raw
        width,height,kind,size,pin = LAYOUTS[config['slot']]
        w,h,pixels=decode_png_rgba(replacements['image'])
        check((w,h)==(width,height))
        raw=document.raw
        with Image.frombytes('RGBA',(width,height),pixels) as rgba:
            if kind=='tga':
                check(rgba.getextrema()[3]==(255,255))
                with rgba.convert('RGB') as rgb:
                    return raw[:18]+rgb.tobytes('raw','BGR',0,-1)
            data=rgba.tobytes('raw','BGRA')
        if kind=='ge3':
            data=literal_write(raw[40:],data)
        return raw[:40]+data
