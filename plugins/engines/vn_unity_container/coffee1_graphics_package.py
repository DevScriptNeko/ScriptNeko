# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed loose Unity2018 Coffee Talk textures and unchanged player closure."""
from hashlib import sha256
from pathlib import Path
from json import loads
from .somnium2_rgba_package import Somnium2RgbaPackage, frozen_config, fail
from .coffee1_rgba import Coffee1Physical

VARIANT = 'coffee1-unity2018-reviewed-native-graphics-v1'
SCOPE_SHA256 = 'e89118e27b50d9fed0be336361a022476120811e984c9ac10063787278c1e9d5'


class Coffee1GraphicsPackage(Somnium2RgbaPackage):
    codec_id = 'vn_unity_container:coffee1-reviewed-native-graphics'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        raw = Path(__file__).with_name('coffee1_graphics_scope.json').read_bytes()
        if not 0 < len(raw) <= 256 * 1024 or sha256(raw).hexdigest() != SCOPE_SHA256:
            fail('config', 'Reviewed Coffee Talk native graphics scope changed')
        scope = loads(raw)
        self.groups = tuple(scope['groups'])
        self.readonly = tuple(sorted(scope['readonly'].items()))
        self.required = frozenset(n for g in self.groups for n in g['files']) | frozenset(n for n, _ in self.readonly)
        self.children = tuple(Coffee1Physical(cancellation) for _ in self.groups)
        if len(self.required) != 20 or len(self.groups) != 9 or any(g['kind'] != 'physical' for g in self.groups):
            fail('config', 'Exact reviewed loose Unity2018 texture closure required')

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config)) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed Coffee Talk native graphics closure')

    def assemble(self, indices, readonly, context):
        index = super().assemble(indices, readonly, context)
        if len(index.members) != 558:
            fail('variant', 'Reviewed Coffee Talk game texture scope must remain complete')
        return index
