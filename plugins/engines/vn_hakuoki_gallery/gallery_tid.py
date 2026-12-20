"""Private dispatcher over separately bounded qualified TID codecs.

SPDX-License-Identifier: GPL-3.0-only
Selecting a child never widens that child's geometry or pixel bounds.
"""
from collections.abc import Mapping
from scriptneko.sdk import ImageDocument,GameAssetError
from plugins.vn_dwpack.tid import layout
from .tid_recompressed import TidNativeRecompressed,VARIANT as REGULAR
from .tid_recompressed_tiles import TidNativeTiles,VARIANT as TILED,geometry
from .tid_large_rgba_tiles import TidLargeRgbaTiles,VARIANT as RGBA,checked

ID='vn_hakuoki_gallery:tid'
VARIANT='hakuoki-qualified-native-TID-gallery-dispatch-v1'


def child(raw):
    if type(raw) is not bytes:
        raise GameAssetError('variant','Expected immutable inspected native TID bytes')
    try:
        layout(raw[:128],len(raw))
    except GameAssetError:
        try:
            geometry(raw)
        except GameAssetError:
            checked(raw)
            return TidLargeRgbaTiles(),{'variant':RGBA}
        return TidNativeTiles(),{'variant':TILED}
    return TidNativeRecompressed(),{'variant':REGULAR}


class GalleryTid:
    api_version=1
    codec_id=ID
    version='0.1.0'
    can_write=True
    parallel_decode=True

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the explicit bounded native TID gallery dispatcher')

    def decode(self,raw,config):
        self.validate_config(config)
        codec,local=child(raw)
        doc=codec.decode(raw,local)
        return ImageDocument(ID,raw,doc.frames)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping):
            raise GameAssetError('contract','Expected inspected gallery image and frame replacements')
        before=self.decode(document.raw,config)
        if before!=document:
            raise GameAssetError('snapshot','Gallery native image projection changed')
        codec,local=child(before.raw)
        original=codec.decode(before.raw,local)
        return codec.encode(original,replacements,local)
