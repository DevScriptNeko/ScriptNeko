"""Version-pinned raw texture bundle routes.

SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import ExitStack
import tempfile

from scriptneko.sdk import GameAssetError

from .archive import MAX_MEMBER, _aliases, _size, _write
from .bundle_textures import BUNDLE, RangeReader, UnityTextureBundleCodec
from .coffee2_stream_package import Coffee2StreamPackage
from .freeze import configuration, mapping
from .naninovel_texture import NaninovelTextureLayout
from .texture_package import SerializedTexturePackageCodec

VARIANT = 'seabed-unity2022-raw-stream64-v1'


class SeaBedStreamPackage(Coffee2StreamPackage):
    unity_versions = ('2021.1.7f1', '2022.1.20f1')


class SeaBedTextureArchive(UnityTextureBundleCodec):
    codec_id = 'vn_unity_container:seabed-texture-archive'
    variant = VARIANT
    writer_type = SeaBedStreamPackage
    projection_type = SerializedTexturePackageCodec
    batch_read_api_version = 1
    single_group = True

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.writer = self.writer_type(cancellation)
        self.package = self.projection_type(cancellation)

    @classmethod
    def validate_config(cls, config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid SeaBed texture archive configuration') from error
        if dict(config) != {'variant': cls.variant}:
            raise GameAssetError('config', 'Select the explicit SeaBed texture bundle variant')

    def inspect(self, source, config):
        index = super().inspect(source, config)
        groups = index.state.groups
        if not index.members or (self.single_group and len(groups) != 1):
            raise GameAssetError('variant', 'Unexpected number of native texture groups')
        if any(group.unity_version not in self.writer.unity_versions for group in groups):
            raise GameAssetError('variant', 'Unsupported SeaBed player version')
        return index

    def read_members(self, source, index, keys, open_output, config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid SeaBed texture batch configuration') from error
        fresh = self.checked(source, index, config)
        if (type(keys) is not tuple or len(keys) > len(fresh.members)
                or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            raise GameAssetError('contract', 'SeaBed texture batch requires unique bounded member keys')
        reader = RangeReader(source, self.bundle, fresh.state.bundle_index)
        nodes = self.streams(reader, fresh.state.bundle_index)
        for key in keys:
            entry = fresh.member(key).state
            member = fresh.state.groups[entry.group].texture_index.member(entry.member_key)
            with open_output(key) as output:
                if _aliases(source, output):
                    raise GameAssetError('stream', 'SeaBed texture output must differ from source')
                self.package.project(nodes, member, output)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config = configuration(config)
            replacements = mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid SeaBed native replacements') from error
        fresh = self.checked(source, index, config)
        if _aliases(source, output):
            raise GameAssetError('stream', 'SeaBed texture output must differ from source')
        for stream in replacements.values():
            if _aliases(stream, source) or _aliases(stream, output):
                raise GameAssetError('stream', 'SeaBed texture replacement must use an independent stream')
        nodes = self.streams(RangeReader(source, self.bundle, fresh.state.bundle_index), fresh.state.bundle_index)
        changed_groups = {}
        for key, body in replacements.items():
            entry = fresh.member(key).state
            changed_groups.setdefault(entry.group, {})[entry.member_key] = body
        node_changes = {}
        by_name = {m.name: m.key for m in fresh.state.bundle_index.members}
        with ExitStack() as owned:
            # Native package witnesses deliberately reread complete inputs.
            # Materialize only affected groups once so those checks do not
            # repeatedly decompress the same virtual resource nodes. The
            # compressed physical source remains independently checked.
            needed = set()
            for group_number in changed_groups:
                group = fresh.state.groups[group_number]
                params = self.group_config(group, fresh.state.bundle_index)
                needed.update((params['asset_file'], *group.resources))
            for name in sorted(needed):
                original = nodes[name]
                size = _size(original)
                captured = owned.enter_context(tempfile.SpooledTemporaryFile(max_size=2 * 1024**2))
                for block in self.writer.serialized.blocks(original, 0, size):
                    _write(captured, block)
                if _size(captured) != size:
                    raise GameAssetError('stream', 'Native resource snapshot was truncated')
                captured.seek(0)
                nodes[name] = captured
            self.checked(source, index, config)
            for group_number, changed in changed_groups.items():
                group = fresh.state.groups[group_number]
                params = self.group_config(group, fresh.state.bundle_index)
                names = (params['asset_file'], *group.resources)
                native = {name: nodes[name] for name in names}
                outputs = {name: owned.enter_context(tempfile.SpooledTemporaryFile(max_size=2 * 1024**2))
                           for name in names}
                context = self._context()
                write_index = self.writer.inspect(native, params, context=context)
                if write_index.members != group.texture_index.members:
                    raise GameAssetError('conflict', 'SeaBed texture projection changed before rebuild')
                self.writer.rebuild(native, write_index, changed, outputs, params, context=context)
                for name, stream in outputs.items():
                    if _size(stream) > MAX_MEMBER:
                        raise GameAssetError('limit', 'Changed SeaBed node exceeds its native size limit')
                    if self.writer.witness(stream) != self.writer.witness(native[name]):
                        node = by_name[name]
                        if node in node_changes:
                            raise GameAssetError('conflict', 'Texture groups changed the same native resource')
                        node_changes[node] = stream
            self.checked(source, index, config)
            self.bundle.rebuild(source, fresh.state.bundle_index, node_changes, output, {'variant': BUNDLE})
        self.checked(source, index, config)


class NaninovelStreamPackage(NaninovelTextureLayout, Coffee2StreamPackage):
    unity_versions = ('2021.3.40f1',)


class NaninovelProjection(NaninovelTextureLayout, SerializedTexturePackageCodec):
    pass


class NaninovelTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:naninovel-texture-archive'
    variant = 'naninovel-unity2021-raw-stream64-v1'
    writer_type = NaninovelStreamPackage
    projection_type = NaninovelProjection
