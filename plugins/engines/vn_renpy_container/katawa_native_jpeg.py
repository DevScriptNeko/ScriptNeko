# SPDX-License-Identifier: GPL-3.0-only
"""Fingerprint-admitted native JPEG editing for the installed Katawa build."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ImageDocument, RasterImageCodec, decode_png_rgba
from .analogue_native_jpeg import IMAGE_CONFIG, build, layout_pin, require
from .katawa_native_jpeg_catalogue import STOCK


CODEC_ID = 'vn_renpy_container:katawa-native-jpeg'
BOUNDS = (4560,1800,4320000)
LAYOUTS = {name:frozenset(group.values()) for name,group in STOCK.items()}


class KatawaNativeJpeg(RasterImageCodec):
    def __init__(self):
        super().__init__(CODEC_ID)

    def validate_config(self,options):
        require(isinstance(options,Mapping) and set(options)=={'group'}
                and type(options['group']) is str and options['group'] in STOCK,
                'Select the exact Katawa JPEG archive group')

    def decode(self,raw,options):
        self.validate_config(options)
        fingerprint=layout_pin(raw,size_limit=BOUNDS)
        require(fingerprint in LAYOUTS[options['group']],'JPEG layout is outside the Katawa archive scope')
        return super().decode(raw,IMAGE_CONFIG)

    def encode(self,document,replacements,options):
        self.validate_config(options)
        require(isinstance(replacements,Mapping) and type(document) is ImageDocument
                and type(document.raw) is bytes,'Expected the original Katawa image and an edit map')
        source=document.raw
        fingerprint=STOCK[options['group']].get(sha256(source).hexdigest())
        require(fingerprint is not None and layout_pin(source,size_limit=BOUNDS)==fingerprint
                and document==self.decode(source,options),'JPEG export must retain its admitted stock snapshot')
        frame,=document.frames
        require(set(replacements)<={frame.frame_id},'JPEG replacement must select its native frame')
        if not replacements:
            return source
        width,height,pixels=decode_png_rgba(replacements[frame.frame_id])
        require((width,height)==(frame.width,frame.height),'JPEG replacement must retain native dimensions')
        if pixels==decode_png_rgba(frame.png)[2]:
            return source
        return build(source,pixels,size_limit=BOUNDS)
