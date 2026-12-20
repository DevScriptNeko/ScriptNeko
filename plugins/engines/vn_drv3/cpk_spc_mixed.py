# SPDX-License-Identifier: GPL-3.0-only
"""Staged CPK transport for exact, admitted text and mip projection members."""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember

from .cpk_spc import CpkSpcText, MAX_REBUILT_SPC, MAX_TEXT, VARIANT, fail, read_at, spc_index
from .packed_texture import pack_projection, unpack_projection
from .packed_texture import HEADER as PACKED_HEADER
from .texture_transport import NativeTexture, TextureExtent, project_texture, projection_size, rebuild_spc_textures


FORMAT = 'vn_drv3:cpk-spc-mixed'
MIXED_VARIANT = 'drv3-pc-clear-cpk-toc-spc-mixed-v1'


@dataclass(frozen=True)
class ImageLeaf:
    outer: int
    texture: NativeTexture


def config_texture(item):
    if (not isinstance(item, (tuple, list)) or len(item) != 4
            or any(type(value) is not int for value in item[:3])
            or not 1 <= item[0] <= 8192 or not 1 <= item[1] <= 8192 or item[2] not in (1, 15, 17, 20, 28)
            or not isinstance(item[3], (tuple, list)) or not 1 <= len(item[3]) <= max(item[:2]).bit_length()):
        fail('Expected bounded native texture geometry')
    extents = []
    for extent in item[3]:
        if (not isinstance(extent, (tuple, list)) or len(extent) != 3
                or any(type(value) is not int for value in extent)
                or not 0 <= extent[0] < 16384 or not 0 <= extent[1] < MAX_REBUILT_SPC
                or not 0 < extent[2] <= MAX_REBUILT_SPC - extent[1]):
            fail('Expected a bounded native texture bank extent')
        extents.append(TextureExtent(*extent))
    value = NativeTexture(*item[:3], tuple(extents))
    projection_size(value)
    return value


class CpkSpcMixed(CpkSpcText):
    codec_id = FORMAT
    outer_edit_limit = MAX_REBUILT_SPC
    batch_read_api_version = 1

    def __init__(self, cancellation=None, *, image_catalogs=None):
        super().__init__(cancellation)
        self.image_catalogs = MappingProxyType({
            key: MappingProxyType({
                path: tuple(config_texture(item) for item in entries)
                for path, entries in groups.items()
            })
            for key, groups in (image_catalogs or {}).items()
        })

    @staticmethod
    def text_config(config):
        return {'variant': VARIANT, 'spc': config['spc']}

    def image_groups(self, config):
        images = config['images']
        if type(images) is str:
            if images not in self.image_catalogs or not config.get('packed', False):
                fail('Select a locally admitted packed image catalog')
            return self.image_catalogs[images]
        return {path: tuple(config_texture(item) for item in entries) for path, entries in images.items()}

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) - {'variant', 'spc', 'images', 'packed'}
                or not {'variant', 'spc', 'images'} <= config.keys()
                or type(config.get('packed', False)) is not bool
                or config['variant'] != MIXED_VARIANT):
            fail('Select a qualified mixed CPK/SPC projection')
        CpkSpcText.validate_config(self.text_config(config))
        images = config['images']
        if type(images) is str:
            if images not in self.image_catalogs or not config.get('packed', False):
                fail('Select a locally admitted packed image catalog')
            return
        if not isinstance(images, Mapping) or not 1 <= len(images) <= 512:
            fail('Select a qualified image projection')
        for path, textures in images.items():
            if (type(path) is not str or not 1 <= len(path) <= 512 or not path.lower().endswith('.spc')
                    or not isinstance(textures, (tuple, list)) or not 1 <= len(textures) <= 4096):
                fail('Expected exact qualified texture archive names')
            for item in textures:
                config_texture(item)

    def inspect(self, source, config):
        self.validate_config(config)
        text = CpkSpcText(self.cancellation).inspect(source, self.text_config(config))
        leaves = list(text.members)
        by_name = {record.name: position for position, record in enumerate(text.state.outer)}
        packed = config.get('packed', False)
        for path, admitted in self.image_groups(config).items():
            if path not in by_name:
                fail('Qualified image SPC is unavailable')
            position = by_name[path]
            if packed:
                record = text.state.outer[position]
                entries = spc_index(source, record.start, record.size, limit=self.outer_edit_limit)
                banks = {}
            for ordinal, texture in enumerate(admitted):
                self.cancellation.check()
                size = (len(pack_projection(project_texture(source, entries, texture, banks, origin=record.start)))
                        if packed else projection_size(texture))
                leaves.append(ArchiveMember(f'{position}-image-{ordinal}', f'{path}/texture-{ordinal:05d}.d3tx',
                                           size, ImageLeaf(position, texture)))
        return ArchiveIndex(FORMAT, tuple(leaves), text.state)

    def read_member(self, source, index, member_key, output, config):
        member = index.member(member_key)
        if not isinstance(member.state, ImageLeaf):
            return super().read_member(source, index, member_key, output, config)
        self.cancellation.check()
        record = index.state.outer[member.state.outer]
        entries = spc_index(source, record.start, record.size, limit=self.outer_edit_limit)
        raw = project_texture(source, entries, member.state.texture, {}, origin=record.start)
        self.write(output, pack_projection(raw) if config.get('packed', False) else raw)

    def read_members(self, source, index, keys, open_output, config):
        last_outer = None
        record = entries = banks = None
        for key in keys:
            self.cancellation.check()
            leaf = index.member(key).state
            with open_output(key) as output:
                if not isinstance(leaf, ImageLeaf):
                    super().read_member(source, index, key, output, config)
                    continue
                if last_outer != leaf.outer:
                    record = index.state.outer[leaf.outer]
                    entries = spc_index(source, record.start, record.size, limit=self.outer_edit_limit)
                    banks = {}
                    last_outer = leaf.outer
                raw = project_texture(source, entries, leaf.texture, banks, origin=record.start)
                self.write(output, pack_projection(raw) if config.get('packed', False) else raw)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        packed = config.get('packed', False)
        groups = defaultdict(lambda: ({}, {}))
        for key, stream in replacements.items():
            self.cancellation.check()
            leaf = index.member(key).state
            size = stream.seek(0, 2)
            if isinstance(leaf, ImageLeaf):
                if not 0 < size <= projection_size(leaf.texture) + PACKED_HEADER.size or (
                        not packed and size != projection_size(leaf.texture)):
                    fail('Replacement texture differs from admitted native extent')
                groups[leaf.outer][1][leaf.texture] = (stream, size)
            else:
                position, member, _ = leaf
                if not 0 < size <= MAX_TEXT:
                    fail('Replacement exceeds the qualified SPC text extent')
                groups[position][0][member] = (stream, size)
        self.rebuild_outer(source, index.state,
                           {position: self.editor(*group, packed) for position, group in groups.items()}, output)

    @staticmethod
    def editor(text, images, packed):
        def edit(raw):
            if sum(size for _, size in (*text.values(), *images.values())) > MAX_REBUILT_SPC:
                fail('Cumulative SPC replacements exceed their bounded extent')
            projections = {texture: read_at(stream, 0, size) for texture, (stream, size) in images.items()}
            if packed:
                if sum(map(projection_size, projections)) > MAX_REBUILT_SPC:
                    fail('Expanded SPC replacements exceed their bounded extent')
                projections = {texture: unpack_projection(data) for texture, data in projections.items()}
            return rebuild_spc_textures(
                raw, projections,
                {member: read_at(stream, 0, size) for member, (stream, size) in text.items()},
            )

        return edit
