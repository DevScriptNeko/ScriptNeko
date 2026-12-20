# SPDX-License-Identifier: GPL-3.0-only
from types import FunctionType
from . import cbg2_alpha, scenario, wonderful_cbg2
from .archive import BgiArc20Codec
from scriptneko.sdk import ImageDocument,ImageFrame,GameAssetError,decode_png_rgba,encode_rgba_png
CONFIG = {'variant': 'wonderful-steam-658620-exact-alpha'}

CLOSED_LAYOUT = scenario.BgiScenario.layout


class WonderfulScenario(scenario.BgiScenario):
    format_id = 'vn_bgi:wonderful-steam-base-v1'


WonderfulScenario.layout = FunctionType(CLOSED_LAYOUT.__code__,
    CLOSED_LAYOUT.__globals__|{'NONARY':scenario.NONARY|frozenset({257, 260, 780, 782, 274, 275, 276, 284, 799, 800, 289, 290, 291, 292, 417, 421, 423, 300, 301, 568, 572, 576, 321, 706, 323, 324, 325, 326, 327, 708, 967, 332, 344, 350, 360, 1009, 252})},
    argdefs=CLOSED_LAYOUT.__defaults__)
WonderfulScenario.layout.__kwdefaults__ = CLOSED_LAYOUT.__kwdefaults__


class ImageArc(BgiArc20Codec):
    codec_id = 'vn_bgi:wonderful-cbg2-arc'

    def _plain(self,source,offset,size):
        header = self._read(source,offset,min(size,48))
        if len(header)!=48 or header[:16]!=b'CompressedBG___\0' or header[46:48]!=b'\x02\0':
            raise GameAssetError('variant','The exact Wonderful CBG2 carrier is required')


class Alpha:
    api_version = 1
    version = '1.0.0'
    can_write = True
    parallel_decode = True
    codec_id = 'vn_bgi:wonderful-cbg2-alpha'

    def __init__(self):
        self.native = wonderful_cbg2.native

    def validate_config(self,config):
        if dict(config)!=CONFIG:
            raise GameAssetError('variant','Select the exact Wonderful CBG2 alpha route')

    def decode(self,raw,config):
        self.validate_config(config)
        width,height,rgba = self.native(raw)
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',encode_rgba_png(width,height,rgba),
            width,height),),(width,height,rgba))

    def encode(self,doc,replacements,config):
        self.validate_config(config)
        if not replacements:
            return doc.raw
        width,height,original = self.native(doc.raw)
        new_w,new_h,target = decode_png_rgba(replacements['image'])
        if (width,height)!=(new_w,new_h) or any(original[c::4]!=target[c::4] for c in range(3)):
            raise GameAssetError('variant','Only transparency may change in this private CBG2 route')
        if original==target:
            return doc.raw
        tail = cbg2_alpha.alpha_start(doc.raw)
        result = doc.raw[:tail]+cbg2_alpha.write_alpha(target[3::4],lambda:None)
        assert self.native(result)==(width,height,target)
        return result
