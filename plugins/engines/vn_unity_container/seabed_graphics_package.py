"""Exact mixed-edition SeaBed native graphics and immutable local loader closure.

SPDX-License-Identifier: GPL-3.0-only
Qualified with the complete registered native SDK mixed-edit and fresh-read host.
"""
from hashlib import sha256
from json import loads
from pathlib import Path

from .somnium2_rgba_package import Somnium2RgbaPackage, frozen_config, fail
from .seabed_2019_texture import SeaBed2019Bundle, SeaBed2019PatchBundle
from .seabed_recent_texture import SeaBed2021Bundle, SeaBed2021Physical, SeaBed2022Bundle, SeaBed2022Physical

VARIANT = 'seabed-reviewed-native-rgba-graphics-v1'
SCOPE_SHA256 = '24d5a074017e4e01ad47efd20fc6e7ee96952b7f88feddd8ae1fcfe0661d00aa'
BUNDLES = {'2019.2.12f1': SeaBed2019Bundle, '2019.2.14f1': SeaBed2019PatchBundle,
           '2021.1.7f1': SeaBed2021Bundle, '2022.1.20f1': SeaBed2022Bundle}
PHYSICAL = {'2021.1.7f1': SeaBed2021Physical, '2022.1.20f1': SeaBed2022Physical}


class SeaBedGraphicsPackage(Somnium2RgbaPackage):
    codec_id = 'vn_unity_container:seabed-reviewed-native-graphics'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        raw = Path(__file__).with_name('seabed_graphics_scope.json').read_bytes()
        if not 0 < len(raw) <= 256*1024 or sha256(raw).hexdigest() != SCOPE_SHA256:
            fail('config','Reviewed SeaBed native graphics scope metadata changed')
        scope = loads(raw)
        self.groups = tuple(scope['groups'])
        self.readonly = tuple(sorted(scope['readonly'].items()))
        self.required = frozenset(name for group in self.groups for name in group['files']) | frozenset(name for name,_ in self.readonly)
        self.children = tuple((BUNDLES[group['unity_version']] if group['kind']=='bundle'
                               else PHYSICAL[group['unity_version']])(cancellation) for group in self.groups)
        if (len(self.groups),len(self.required),scope['total_textures'],scope['font_atlases']) != (246,498,3607,66):
            fail('config','Exact reviewed SeaBed gallery and loader closure required')

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config)) != {'variant':VARIANT}:
            fail('config','Select the reviewed mixed-edition SeaBed native graphics graph')

    def assemble(self, indices, readonly, context):
        if len(indices) != len(self.groups) or any(len(index.members) != group['textures']
                                                   for index,group in zip(indices,self.groups,strict=True)):
            fail('variant','Every reviewed SeaBed native graphics group must remain complete')
        index = super().assemble(indices,readonly,context)
        if len(index.members) != 3607:
            fail('variant','Reviewed SeaBed positive Texture2D corpus must remain complete')
        return index
