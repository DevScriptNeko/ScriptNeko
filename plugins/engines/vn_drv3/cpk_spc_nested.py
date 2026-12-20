# SPDX-License-Identifier: GPL-3.0-only
"""Extend the mixed CPK view with admitted texture banks one SPC level deeper."""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from itertools import groupby
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember

from .cpk_spc import MAX_REBUILT_SPC, MAX_TEXT, fail, read_at, rebuild_spc, spc_index
from .cpk_spc_mixed import CpkSpcMixed, ImageLeaf, config_texture
from .packed_texture import HEADER as PACKED_HEADER, pack_projection, unpack_projection
from .spc_storage import unpack
from .texture_transport import NativeTexture, project_texture, projection_size, rebuild_spc_textures


FORMAT = 'vn_drv3:cpk-spc-mixed-nested'


@dataclass(frozen=True, slots=True)
class NestedLeaf:
    outer: int
    member: int
    texture: NativeTexture


def unpack_child(source, entries, child):
    if not 0 <= child < len(entries):
        fail('Nested SPC identity is outside its parent')
    item = entries[child]
    if not item.name.casefold().endswith('.spc') or not 0 < item.expanded <= MAX_REBUILT_SPC:
        fail('Expected an admitted nested SPC')
    return unpack(read_at(source, item.start, item.stored, limit=MAX_REBUILT_SPC), item.mode, item.expanded)


def open_child(parent, entries, child):
    raw = unpack_child(parent, entries, child)
    source = BytesIO(raw)
    return source, spc_index(source, 0, len(raw), limit=MAX_REBUILT_SPC), {}


class CpkSpcMixedNested(CpkSpcMixed):
    codec_id = FORMAT

    def __init__(self, cancellation=None, *, image_catalogs=None, nested_catalogs=None):
        super().__init__(cancellation, image_catalogs=image_catalogs)
        self.nested_catalogs = MappingProxyType({
            catalog: MappingProxyType({path: tuple((member, config_texture(texture)) for member, texture in rows)
                                       for path, rows in source.items()})
            for catalog, source in (nested_catalogs or {}).items()
        })

    @staticmethod
    def base(config):
        return {key: value for key, value in config.items() if key != 'nested'}

    def validate_config(self, config):
        if not isinstance(config, Mapping):
            fail('Expected an explicit nested CPK projection')
        super().validate_config(self.base(config))
        key = config.get('nested')
        if type(key) is not str or key not in self.nested_catalogs:
            fail('Select an explicitly admitted nested SPC catalog')

    def inspect(self, source, config):
        self.validate_config(config)
        # Parent invokes self.validate_config, so run it on the base transport.
        base = CpkSpcMixed(self.cancellation)
        base.image_catalogs = self.image_catalogs
        prior = base.inspect(source, self.base(config))
        by_name = {record.name: i for i, record in enumerate(prior.state.outer)}
        packed = config.get('packed', False)
        leaves = list(prior.members)
        for path, textures in self.nested_catalogs[config['nested']].items():
            if path not in by_name:
                fail('Qualified nested SPC parent is unavailable')
            position = by_name[path]
            outer = prior.state.outer[position]
            parent = BytesIO(read_at(source, outer.start, outer.size, limit=self.outer_edit_limit))
            entries = spc_index(parent, 0, outer.size, limit=self.outer_edit_limit)
            previous = None
            for ordinal, (child, texture) in enumerate(textures):
                self.cancellation.check()
                if previous != child:
                    inner = open_child(parent, entries, child)
                    previous = child
                raw = project_texture(inner[0], inner[1], texture, inner[2])
                size = len(pack_projection(raw)) if packed else projection_size(texture)
                leaves.append(ArchiveMember(f'{position}-nested-{ordinal}', f'{path}/nested-{ordinal:05d}.d3tx',
                                           size, NestedLeaf(position, child, texture)))
        return ArchiveIndex(self.codec_id, tuple(leaves), prior.state)

    def read_member(self, source, index, member_key, output, config):
        item = index.member(member_key).state
        if not isinstance(item, NestedLeaf):
            return super().read_member(source, index, member_key, output, config)
        self.cancellation.check()
        outer = index.state.outer[item.outer]
        parent = BytesIO(read_at(source, outer.start, outer.size, limit=self.outer_edit_limit))
        inner = open_child(parent, spc_index(parent, 0, outer.size, limit=self.outer_edit_limit), item.member)
        raw = project_texture(inner[0], inner[1], item.texture, inner[2])
        self.write(output, pack_projection(raw) if config.get('packed', False) else raw)

    def read_members(self, source, index, keys, open_output, config):
        packed = config.get('packed', False)
        for nested, subset in groupby(keys, lambda key: isinstance(index.member(key).state, NestedLeaf)):
            if not nested:
                super().read_members(source, index, subset, open_output, config)
                continue
            previous_outer = previous_child = None
            for key in subset:
                self.cancellation.check()
                leaf = index.member(key).state
                if leaf.outer != previous_outer:
                    outer = index.state.outer[leaf.outer]
                    parent = BytesIO(read_at(source, outer.start, outer.size, limit=self.outer_edit_limit))
                    entries = spc_index(parent, 0, outer.size, limit=self.outer_edit_limit)
                    previous_outer, previous_child = leaf.outer, None
                if leaf.member != previous_child:
                    inner = open_child(parent, entries, leaf.member)
                    previous_child = leaf.member
                raw = project_texture(inner[0], inner[1], leaf.texture, inner[2])
                with open_output(key) as output:
                    self.write(output, pack_projection(raw) if packed else raw)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        packed = config.get('packed', False)
        groups = defaultdict(lambda: ({}, {}, defaultdict(dict)))
        for key, stream in replacements.items():
            self.cancellation.check()
            leaf = index.member(key).state
            size = stream.seek(0, 2)
            if isinstance(leaf, (ImageLeaf, NestedLeaf)):
                expected = projection_size(leaf.texture)
                if not 0 < size <= expected + PACKED_HEADER.size or (not packed and size != expected):
                    fail('Replacement texture differs from admitted native extent')
                group = groups[leaf.outer][1] if isinstance(leaf, ImageLeaf) else groups[leaf.outer][2][leaf.member]
                if leaf.texture in group:
                    fail('Duplicate replacement native texture')
                group[leaf.texture] = (stream, size)
            else:
                position, member, _ = leaf
                if not 0 < size <= MAX_TEXT:
                    fail('Replacement exceeds the admitted text extent')
                groups[position][0][member] = (stream, size)
        self.rebuild_outer(source, index.state, {i: self.editor(*group, packed) for i, group in groups.items()}, output)

    @staticmethod
    def editor(text, direct, nested, packed):
        original_editor = CpkSpcMixed.editor(text, direct, packed)

        def edit(raw):
            revised = original_editor(raw) if text or direct else raw
            if not nested:
                return revised
            if sum(projection_size(texture) for textures in nested.values() for texture in textures) > MAX_REBUILT_SPC:
                fail('Nested texture replacements exceed the expanded native parent budget')
            parent = BytesIO(revised)
            entries = spc_index(parent, 0, len(revised), limit=MAX_REBUILT_SPC)
            children = {}
            for child, changes in nested.items():
                native = unpack_child(parent, entries, child)
                textures = {texture: read_at(stream, 0, size) for texture, (stream, size) in changes.items()}
                if packed:
                    textures = {texture: unpack_projection(value) for texture, value in textures.items()}
                changed = rebuild_spc_textures(native, textures)
                if native != changed:
                    children[child] = changed
            return rebuild_spc(revised, children, limit=MAX_REBUILT_SPC) if children else revised

        return edit
