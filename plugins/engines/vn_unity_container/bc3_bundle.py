# SPDX-License-Identifier: GPL-3.0-only
"""Separate small UnityFS DXT5 projection; fresh complete SHA checks, no cache."""
from collections.abc import Mapping
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .bundle_textures import UnityTextureBundleCodec, Group, TextureEntry, Snapshot, RangeReader
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT as BUNDLE
from .bc3_package import Bc3SerializedPackageCodec, VARIANT as PACKAGE, MAX_NATIVE_SOURCE
from .texture_bc3 import UNITY
from .snapshot import same
from .freeze import configuration as capture_configuration
from .archive import _size, MAX_MEMBER

VARIANT = 'unityfs-native-dxt5-texture-objects-palette-v1'


class Bc3UnityTextureBundleCodec(UnityTextureBundleCodec):
    codec_id = 'vn_unity_container:bundle-bc3-textures'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.bundle = PlainUnityFSArchiveCodec(cancellation)
        self.package = Bc3SerializedPackageCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the explicit bounded Unity DXT5 palette object projection')

    @staticmethod
    def group_config(group, index):
        asset = index.member(group.asset_key)
        return {'variant': PACKAGE, 'unity_version': group.unity_version, 'asset_file': asset.name,
                'resource_files': list(group.resources), 'resource_aliases': dict(group.aliases)}

    def digest(self, source):
        size = _size(source)
        if not 0 <= size <= MAX_NATIVE_SOURCE:
            raise GameAssetError('limit', 'Initial Unity DXT5 bundle is bounded to64MiB')
        # Genuine complete outer index remains the structural gate before full hashing.
        gate = self.bundle.inspect(source, {'variant': BUNDLE})
        if gate.state.size != size:
            raise GameAssetError('conflict', 'Unity DXT5 bundle size changed')
        result = sha256()
        for offset in range(0, size, 65536):
            result.update(self.bundle._read(source, offset, min(65536, size - offset)))
        if _size(source) != size:
            raise GameAssetError('conflict', 'Unity DXT5 bundle changed during full proof hash')
        return size, result.digest()

    def inspect(self, source, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unity DXT5 bundle configuration cannot be captured') from error
        self.validate_config(config)
        if _size(source) > MAX_NATIVE_SOURCE:
            raise GameAssetError('limit', 'Initial Unity DXT5 bundle exceeds64MiB')
        context = self._context()
        index = self.bundle.inspect(source, {'variant': BUNDLE})
        nodes = self.streams(RangeReader(source, self.bundle, index), index)
        resources = tuple(member.name for member in index.members if member.name.lower().endswith(('.ress', '.resource')))
        members, groups = [], []
        for member in index.members:
            if member.size < 20 or member.state.flags != 4:
                continue
            stream = nodes[member.name]
            stream.seek(0)
            prefix = stream.read(min(64, member.size))
            if len(prefix) < 20 or struct.unpack_from('>I', prefix, 8)[0] != 17:
                continue
            stream.seek(20)
            try:
                unity = stream.read(min(64, max(0, member.size - 20))).split(b'\0', 1)[0].decode('ascii', 'strict')
            except UnicodeError:
                continue
            if unity != UNITY:
                continue
            aliases = []
            for resource in resources:
                aliases.extend([(f'archive:/{member.name}/{resource}', resource), (f'archive:/{resource}', resource)])
            params = {'variant': PACKAGE, 'unity_version': unity, 'asset_file': member.name,
                'resource_files': list(resources), 'resource_aliases': dict(aliases)}
            supplied = {name: nodes[name] for name in [member.name, *resources]}
            texture_index = self.package.inspect(supplied, params, context=context)
            group_number = len(groups)
            groups.append(Group(member.key, unity, resources, tuple(aliases), texture_index))
            for texture in texture_index.members:
                if texture.size <= MAX_MEMBER - member.size:
                    members.append(ArchiveMember(member.key + '-' + texture.key, member.key + '/' + texture.name,
                        texture.size, TextureEntry(group_number, texture.key)))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(index, tuple(groups)))

    def checked(self, source, index, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unity DXT5 bundle configuration cannot be captured') from error
        self.validate_config(config)
        before = self.digest(source)
        fresh = self.inspect(source, config)
        try:
            valid = (type(index) is ArchiveIndex and same(index, fresh)
                     and all(index._members_by_key.get(member.key) is member for member in index.members))
        except AttributeError as error:
            raise GameAssetError('snapshot', 'Unity DXT5 native index lacks a required field') from error
        if not valid or self.digest(source) != before:
            raise GameAssetError('conflict', 'Unity DXT5 complete source or typed graph changed')
        return fresh

    def read_member(self, source, index, key, output, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unity DXT5 bundle configuration cannot be captured') from error
        before = self.digest(source)
        super().read_member(source, index, key, output, config)
        if self.digest(source) != before:
            raise GameAssetError('conflict', 'Unity DXT5 physical source changed during member output')

    def rebuild(self, source, index, replacements, output, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unity DXT5 bundle configuration cannot be captured') from error
        before = self.digest(source)
        super().rebuild(source, index, replacements, output, config)
        if self.digest(source) != before:
            raise GameAssetError('conflict', 'Unity DXT5 physical source changed during native rebuild')
