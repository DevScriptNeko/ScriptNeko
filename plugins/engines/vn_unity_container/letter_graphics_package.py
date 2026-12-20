# SPDX-License-Identifier: GPL-3.0-only
"""Exact The Letter graphics graph plus unchanged reviewed local loader.

The original loader uses the one-argument LoadFromFile overload. No loader,
CRC policy, manifest or native game implementation is changed or distributed.
"""
from hashlib import sha256
from json import loads
from pathlib import Path
from scriptneko.sdk import GameAssetError
from .somnium2_rgba_package import Somnium2RgbaPackage, frozen_config
from .letter_texture import LetterTextureBundle, LetterPhysicalTextures

VARIANT = 'letter-unity2019-reviewed-local-graphics-v1'
SCOPE_SHA256 = '067b25f45862a49eefd7ac9ea1ffa48c4d9561d1ea9424da6f382b480387e911'


class LetterGraphicsPackage(Somnium2RgbaPackage):
    codec_id = 'vn_unity_container:letter-reviewed-graphics'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        raw = Path(__file__).with_name('letter_texture_scope.json').read_bytes()
        if len(raw)>256*1024 or sha256(raw).hexdigest()!=SCOPE_SHA256:
            raise GameAssetError('config','Reviewed Letter graphics scope metadata changed')
        scope = loads(raw)
        self.groups = tuple(scope['groups'])
        self.readonly = tuple(sorted(scope['readonly'].items()))
        self.required = frozenset(name for group in self.groups for name in group['files']) | frozenset(name for name,_ in self.readonly)
        if len(self.groups)!=62 or len(self.required)!=69 or scope['total_textures']!=1173:
            raise GameAssetError('config','Exact Letter graphics and loader scope required')
        self.children = tuple(LetterTextureBundle(cancellation) if group['kind']=='bundle'
                              else LetterPhysicalTextures(cancellation) for group in self.groups)

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config))!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact reviewed Letter native graphics graph')
