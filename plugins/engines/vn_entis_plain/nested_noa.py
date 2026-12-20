# SPDX-License-Identifier: GPL-3.0-only
"""Flatten a single nested NOA level while preserving the stock archive transport."""
from collections import defaultdict
from collections.abc import Mapping
from contextlib import contextmanager, nullcontext
from io import BytesIO
from itertools import groupby

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .bmf import layout as bmf_layout
from .noa import CHUNK, CONFIG, MAX_MEMBERS, NoaArchive, aliases, length, read

CODEC = 'vn_entis_plain:nested-noa'
VARIANT = 'entis-study-steady-nested-stills-v1'
MAX_CHILD = 32 * 1024**2
MAX_BMF = 48 * 1024**2
ROOT_FONT_CATALOGS = {'msgfont_h.bmf': 6, 'msgfont_v.bmf': 1}


class NestedNoa:
    codec_id = CODEC
    version = '1.0.0'
    api_version = 1
    batch_read_api_version = 1
    can_write = True

    def __init__(self, cancellation=None):
        self.archive = NoaArchive(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the exact Study Steady nested NOA variant')

    @contextmanager
    def child(self, source, parent, key):
        member = parent.member(key)
        if not member.name.endswith('.noa') or member.size > MAX_CHILD:
            raise GameAssetError('layout', 'Nested UI archive exceeds its admitted shape')
        with BytesIO() as stream:
            self.archive.read_members(source, parent, (key,), lambda _: nullcontext(stream), CONFIG)
            yield stream, self.archive.inspect(stream, CONFIG)

    def inspect(self, source, config):
        self.validate_config(config)
        parent = self.archive.inspect(source, CONFIG)
        leaves = [member for member in parent.members if not member.name.endswith('.noa')]
        children = {}
        for member in parent.members:
            if not member.name.endswith('.noa'):
                continue
            with self.child(source, parent, member.key) as (_, child):
                children[member.key] = child
                for leaf in child.members:
                    key = f'{member.key}-{leaf.key}'
                    name = f'{member.name}/{leaf.name}'
                    leaves.append(ArchiveMember(key, name, leaf.size, (member.key, leaf.key)))
        if not children:
            raise GameAssetError('layout', 'No nested NOA members were found')
        return ArchiveIndex(CODEC, tuple(leaves), (parent, children))

    def groups(self, index, keys):
        if type(index) is not ArchiveIndex or index.codec_id != CODEC:
            raise GameAssetError('snapshot', 'Expected a nested NOA index')
        parent, children = index.state
        groups = defaultdict(dict)
        for key in keys:
            entry = index.member(key)
            if not isinstance(entry.state, tuple):
                if entry != parent.member(key):
                    raise GameAssetError('snapshot', 'Flat NOA member changed')
                groups[None][key] = key
                continue
            outer, leaf = entry.state
            prefix = parent.member(outer)
            native = children[outer].member(leaf)
            if entry != ArchiveMember(f'{outer}-{leaf}', f'{prefix.name}/{native.name}', native.size):
                raise GameAssetError('snapshot', 'Nested NOA member changed')
            groups[outer][leaf] = key
        return parent, children, groups

    def read_members(self, source, index, keys, open_output, config):
        self.validate_config(config)
        if type(keys) is not tuple or len(keys) > MAX_MEMBERS or (
            any(type(key) is not str for key in keys) or len(set(keys)) != len(keys) or not callable(open_output)
        ):
            raise GameAssetError('key', 'Nested NOA batch requires distinct member keys')
        parent, children, groups = self.groups(index, keys)
        parent = self.archive.checked(source, parent, CONFIG)
        locations = {key: (outer, native_key) for outer, members in groups.items()
                     for native_key, key in members.items()}
        for outer, run in groupby(keys, key=lambda key: locations[key][0]):
            members = {locations[key][1]: key for key in run}
            if outer is None:
                self.archive.read_members(source, parent, tuple(members), open_output, CONFIG)
                continue
            with self.child(source, parent, outer) as (stream, _):
                @contextmanager
                def open_member(key):
                    with open_output(members[key]) as output:
                        if aliases(source, output):
                            raise GameAssetError('stream', 'Nested NOA output aliases the outer archive')
                        yield output

                self.archive.read_members(stream, children[outer], tuple(members), open_member, CONFIG)

    def read_member(self, source, index, key, output, config):
        if aliases(source, output):
            raise GameAssetError('stream', 'Nested NOA output aliases the outer archive')
        self.read_members(source, index, (key,), lambda _: nullcontext(output), config)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        if not isinstance(replacements, Mapping) or aliases(source, output) or length(output):
            raise GameAssetError('stream', 'Nested rebuild requires a separate empty output')
        parent, children, groups = self.groups(index, replacements)
        parent = self.archive.checked(source, parent, CONFIG)
        for key, stream in replacements.items():
            leaf = index.member(key)
            if aliases(source, stream) or aliases(output, stream):
                raise GameAssetError('stream', 'Nested NOA replacements must use separate streams', leaf.name)
            if leaf.name.casefold().endswith('.eri'):
                continue
            catalogs = ROOT_FONT_CATALOGS.get(leaf.name)
            size = length(stream)
            if key not in groups.get(None, ()) or catalogs is None or not 0 < size <= MAX_BMF:
                raise GameAssetError('image', 'Nested NOA accepts ERI and the original root BMF fonts', leaf.name)
            with BytesIO() as original:
                self.archive.read_member(source, parent, key, original, CONFIG)
                replacement = b''.join(read(stream, start, min(CHUNK, size - start))
                                       for start in range(0, size, CHUNK))
                if any(len(bmf_layout(raw)[2]) != catalogs for raw in (original.getvalue(), replacement)):
                    raise GameAssetError('image', 'Root BMF catalogue count differs from its native slot', leaf.name)
        updated = {key: replacements[key] for key in groups.pop(None, {})}
        rebuilt = []
        try:
            for outer, group in groups.items():
                with self.child(source, parent, outer) as (stream, _):
                    result = BytesIO()
                    rebuilt.append(result)
                    updated[outer] = result
                    patches = {native: replacements[key] for native, key in group.items()}
                    self.archive.rebuild(stream, children[outer], patches, result, CONFIG)
                    if length(result) > MAX_CHILD:
                        raise GameAssetError('limit', 'Rebuilt child NOA exceeds the outer member limit')
            self.archive.rebuild(source, parent, updated, output, CONFIG)
        finally:
            for stream in rebuilt:
                stream.close()
