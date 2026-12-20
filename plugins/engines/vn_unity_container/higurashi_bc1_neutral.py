"""Higurashi Rei 2019.4 BC1 subset with unambiguous alpha interpretation.

SPDX-License-Identifier: GPL-3.0-only
"""
import struct
from .exact_textures import ExactBc1TextureCodec, configuration, signature, MAX_FRAMES
from .texture_bc3 import mapping
from scriptneko.sdk import GameAssetError, decode_png_rgba

AMBIGUOUS = 'bc1_alpha_ambiguous'

def fail(code,message):
    raise GameAssetError(code,message)

def config_capture(config):
    safe=configuration(config,'bc1')
    if safe['unity_version'] not in ('2019.4.36f1', '2019.4.40f1'):
        fail('config','Expected the qualified Higurashi Unity version')
    return safe

def no_new_special(before,after,offset,length,check):
    if (type(before) is not bytes or type(after) is not bytes or len(before)!=len(after)
        or type(offset) is not int or type(length) is not int or offset<0 or length<0
        or length%8 or offset+length>len(before) or not callable(check)):
        fail('bounds','Expected exact bounded BC1 block ranges')
    if before==after:return
    for ordinal,position in enumerate(range(offset,offset+length,8)):
        if ordinal%4096==0:check()
        old,new=before[position:position+8],after[position:position+8]
        if old==new:continue
        if old[:4]!=new[:4]:fail('metadata','BC1 colour endpoints changed')
        left,right=struct.unpack_from('<HH',old)
        if left<=right:
            a,b=struct.unpack_from('<I',old,4)[0],struct.unpack_from('<I',new,4)[0]
            for index in range(16):
                if ((b>>(index*2))&3)==3 and ((a>>(index*2))&3)!=3:
                    fail(AMBIGUOUS,'This texture cannot safely introduce BC1 transparency')

class HigurashiNeutralBC1(ExactBc1TextureCodec):
    codec_id='vn_unity_container:texture2d-higurashi-bc1-neutral'

    def validate_config(self,config):
        config_capture(config)

    def decode(self,raw,config):
        document=super().decode(raw,config_capture(config))
        for frame in document.frames:
            if any(alpha!=255 for alpha in decode_png_rgba(frame.png)[2][3::4]):
                fail(AMBIGUOUS,'This texture has ambiguous BC1 transparency')
        return document

    def encode(self,document,replacements,config):
        original=signature(document,self.codec_id)
        safe=config_capture(config);targets=mapping(replacements,MAX_FRAMES)
        if signature(document,self.codec_id)!=original:fail('snapshot','Image changed during capture')
        for png in targets.values():
            if any(alpha!=255 for alpha in decode_png_rgba(png)[2][3::4]):
                fail(AMBIGUOUS,'This texture requires fully opaque BC1 pixels')
        try:
            result=super().encode(document,targets,safe)
        except GameAssetError as error:
            if error.code=='representability':
                raise GameAssetError('bc1_palette_unsupported',
                    'Some pixels are outside their original BC1 block palette') from error
            raise
        if signature(document,self.codec_id)!=original:fail('snapshot','Image changed during edit')
        layout=document.state.layout
        no_new_special(document.raw,result,layout.pixel_offset,layout.byte_count,self.check)
        return result
