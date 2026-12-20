# SPDX-License-Identifier: GPL-3.0-only
"""Private OPUS graphics closure; public native text integration is separate."""
from hashlib import sha256
from pathlib import Path
from json import loads
from .somnium2_rgba_package import Somnium2RgbaPackage, frozen_config, fail
from .opus_rgba import OpusBundle, OpusPhysical

VARIANT = 'opus-reviewed-native-graphics-local-loader-v1'
SCOPE_SHA256 = 'c3d24b04c60871cd32c36630ad78777ac2aad7944952368582ac1462338a77f5'


class OpusGraphicsPackage(Somnium2RgbaPackage):
    codec_id = 'vn_unity_container:private-opus-complete-graphics'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        raw = Path(__file__).with_name('opus_graphics_scope.json').read_bytes()
        if not 0 < len(raw) <= 256 * 1024 or sha256(raw).hexdigest() != SCOPE_SHA256:
            fail('config', 'Reviewed OPUS graphics scope changed')
        scope = loads(raw)
        self.groups = tuple(scope['groups'])
        self.readonly = tuple(sorted(scope['readonly'].items()))
        self.scene_files = tuple(scope['scene_files'])
        self.primary_text_file = scope['primary_text_file']
        self.required = frozenset(n for g in self.groups for n in g['files']) | frozenset(n for n, _ in self.readonly)
        self.children = tuple(OpusBundle(cancellation) if g['kind'] == 'bundle' else OpusPhysical(cancellation)
                              for g in self.groups)
        if len(self.required) != 264 or len(self.groups) != 209:
            fail('config', 'Exact reviewed OPUS native closure required')

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config)) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed OPUS native graphics closure')

    def assemble(self, indices, readonly, context):
        index = super().assemble(indices, readonly, context)
        if len(index.members) != 3586:
            fail('variant', 'Reviewed OPUS game graphics scope must remain complete')
        return index
