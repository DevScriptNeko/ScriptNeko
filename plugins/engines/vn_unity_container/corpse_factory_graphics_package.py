# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed loose Unity2020 Corpse Factory textures and unchanged player closure."""
from hashlib import sha256
from pathlib import Path
from json import loads
from .somnium2_rgba_package import Somnium2RgbaPackage, frozen_config, fail
from .corpse_factory_rgba import CorpseFactoryPhysical
from .archive import _size

VARIANT = 'corpse-factory-reviewed-native-graphics-v1'
SCOPE_SHA256 = 'f1fa217afa9aff7b6080a15128fee445ea59e2b70d33d5548f545eba9d3c9a79'


class CorpseFactoryGraphicsPackage(Somnium2RgbaPackage):
    codec_id = 'vn_unity_container:corpse-factory-reviewed-native-graphics'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        raw = Path(__file__).with_name('corpse_factory_graphics_scope.json').read_bytes()
        if not 0 < len(raw) <= 256 * 1024 or sha256(raw).hexdigest() != SCOPE_SHA256:
            fail('config', 'Reviewed Corpse Factory native graphics scope changed')
        scope = loads(raw)
        self.groups = tuple(scope['groups'])
        self.readonly = tuple(sorted(scope['readonly'].items()))
        self.required = frozenset(n for g in self.groups for n in g['files']) | frozenset(n for n, _ in self.readonly)
        self.children = tuple(CorpseFactoryPhysical(cancellation) for _ in self.groups)
        if len(self.required) != 10 or len(self.groups) != 1 or any(g['kind'] != 'physical' for g in self.groups):
            fail('config', 'Exact reviewed loose Unity2020 texture closure required')

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config)) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed Corpse Factory native graphics closure')

    def assemble(self, indices, readonly, context):
        index = super().assemble(indices, readonly, context)
        if len(index.members) != 731:
            fail('variant', 'Reviewed Corpse Factory game texture scope must remain complete')
        return index

    def readonly_facts(self, sources):
        # The original audio stream is carried byte-for-byte, never decoded or
        # offered as an editable member. Only this exact reviewed file needs
        # more than the ordinary loader/DLL64MiB bound.
        result = []
        for name, expected in self.readonly:
            source = sources[name]
            size = _size(source)
            limit = 512 * 1024**2 if name == 'CORPSE FACTORY_Data/resources.resource' else 64 * 1024**2
            if not 1 <= size <= limit:
                fail('limit', 'Read-only Corpse Factory closure source exceeds its bound')
            digest = sha256()
            for offset in range(0, size, 65536):
                self.check()
                source.seek(offset)
                raw = source.read(min(65536, size - offset))
                if type(raw) is not bytes or len(raw) != min(65536, size - offset):
                    fail('stream', 'Read-only native closure changed during capture')
                digest.update(raw)
            if digest.hexdigest() != expected or _size(source) != size:
                fail('loader', 'Exact reviewed native loader/audio fingerprint required')
            result.append((name, size, digest.digest()))
        return tuple(result)
