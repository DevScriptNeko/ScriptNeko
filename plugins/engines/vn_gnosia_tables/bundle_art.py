# SPDX-License-Identifier: GPL-3.0-only
"""GNOSIA Steam 1608290. Paired, local UnityFS art and Addressables catalogues.

Only the original, non-overlapping .resS pixel spans may change. The inline
image view is internal to the SDK and never replaces an object in a CAB.
"""
from collections import defaultdict
from hashlib import sha256
from pathlib import PurePosixPath
import re
from tempfile import SpooledTemporaryFile
from zlib import crc32

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext
from plugins.vn_unity_container import exocolonist as view, serialized, texture
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.bundle_textures import NodeStream, RangeReader
from plugins.vn_unity_container.circus_storage import BLOCK, CONFIG, Patch
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.mermaid_large import MermaidLargeBundle
from . import gnosia_catalog as cat

MIB = 1024**2
CFG = {'variant': 'gnosia-local-addressables-2019-v1'}
HEADERS = (cat.SETTINGS, cat.BUNDLE, cat.LOOSE, cat.CHECKSUM)
BOUNDS = (65536, cat.MAX_BUNDLE, cat.MAX_JSON, 32)
FAMILIES = {3: 'raw', 4: 'raw', 10: 'bc1', 12: 'bc3'}
COUNTS = {'background': 37, 'chara': 93, 'event_c': 191, 'event_m': 152, 'precommon': 2}
COUNTS.update({f'{kind}_{lang}': count for lang in ('en', 'jp', 'zh')
               for kind, count in (('help', 68), ('pre', 2), ('systm', 93), ('title', 11))})


def require(ok, message='Unexpected GNOSIA texture bundle layout'):
    if not ok:
        raise GameAssetError('variant', message)


def snapshot(items, n):
    try:
        return mapping(items, n)
    except ValueError as exc:
        raise GameAssetError('contract', 'Invalid GNOSIA package mapping') from exc


class Storage(MermaidLargeBundle):
    def inspect(self, source, config=CONFIG):
        require(0 < _size(source) <= 256*MIB)
        index = self._inspect(source, config, private_node_limit=256*MIB)
        s = index.state
        player, pos = self._string(source, 12)
        engine, _ = self._string(source, pos)
        require((s.format, s.flags, player, engine) == (7, 67, b'5.x.x', cat.UNITY.encode('ascii')))
        require(not any(s.metadata[:16] + s.header_padding + s.data_padding))
        require(s.expanded <= 256*MIB and s.blocks and
                all(x.flags == 3 and 0 < x.expanded <= BLOCK for x in s.blocks))
        require(len(s.nodes) == 2)
        cab, resource = s.nodes
        require(cab.flags == 4 and cab.offset == 0 and re.fullmatch(rb'CAB-[0-9a-f]{32}', cab.name)
                and resource.flags == 0 and resource.name == cab.name + b'.resS'
                and resource.offset == cab.size and resource.offset + resource.size == s.expanded)
        return index

    def checksum(self, source, state):
        result = 0
        for block in state.blocks:
            self._check()
            result = crc32(self.block(source, block), result)
        return result


class BundleArt(view.Package):
    """Use the host's fixed-span image reader and revalidate each batch."""
    codec_id = 'vn_gnosia_tables:bundle-art'

    def __init__(self, cancellation=None):
        self.bundle = Storage(cancellation)
        self.objects = serialized.SerializedArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        try:
            require(dict(configuration(config)) == CFG)
        except ValueError as exc:
            raise GameAssetError('config', 'Select GNOSIA local graphics') from exc

    def validate_context(self, config, *, context):
        self.validate_config(config)
        require(type(context) is NativePackageContext)

    def metadata(self, sources):
        require(len(sources) == 21 and set(HEADERS) <= sources.keys())
        values = []
        for path, limit in zip(HEADERS, BOUNDS, strict=True):
            size = _size(sources[path])
            require(0 < size <= limit)
            values.append(self.objects.read(sources[path], 0, size))
        return values

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        sources = snapshot(sources, 21)
        critical = self.metadata(sources)
        options = cat.validate_set(*critical).validate()
        hashes = [(k, sha256(v).digest()) for k, v in zip(HEADERS, critical, strict=True)]
        members, groups = [], set()
        for path in sorted(sources.keys()-set(HEADERS)):
            name = PurePosixPath(path).name
            stem = name.partition('_assets_all_')[0]
            require(path == cat.BUILDS + name and name in options and stem in COUNTS and stem not in groups)
            groups.add(stem)
            source = sources[path]
            index = self.bundle.inspect(source)
            require(index.state.size == options[name].size and
                    self.bundle.checksum(source, index.state) == options[name].crc,
                    'GNOSIA bundle content differs from its local catalogue')
            digest = sha256()
            for chunk in self.objects.blocks(source, 0, index.state.size):
                digest.update(chunk)
            hashes.append((path, digest.digest()))
            cab, resource = index.state.nodes
            stream = NodeStream(RangeReader(source, self.bundle, index), cab)
            assets = self.objects.inspect(stream, cat.SERIAL)
            ranges = []
            for obj in assets.state.records:
                require(obj.class_id != 89)
                if obj.class_id != 28:
                    continue
                require(0 < obj.size <= 8192)
                offset = assets.state.data_offset + obj.relative_offset
                head = self.objects.read(stream, offset, obj.size)
                layout = texture.describe(head, cat.UNITY, obj.size, allow_blocks=True, allow_streaming_mipmaps=True)
                require(layout.stream_path == f'archive:/{cab.name.decode("ascii")}/{resource.name.decode("ascii")}'
                        and layout.native_format in FAMILIES and 0 < layout.byte_count <= 32*MIB
                        and 0 <= layout.stream_offset <= resource.size-layout.byte_count)
                start = resource.offset + layout.stream_offset
                ranges.append((start, start + layout.byte_count))
                prefix = view.envelope(layout)
                key = f'{stem}-o{obj.ordinal:06d}'
                family = FAMILIES[layout.native_format]
                members.append(ArchiveMember(key, f'{family}/{key}.texture2d',
                                             len(prefix)+layout.byte_count, (path, start, prefix)))
            ranges.sort()
            require(len(ranges) == COUNTS[stem] and all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])))
        require(groups == COUNTS.keys() and len(members) == 997)
        return ArchiveIndex(self.codec_id, tuple(members), tuple(hashes))

    def read_members(self, sources, index, keys, open_output, config, *, context):
        super().read_members(snapshot(sources, 21), index, keys, open_output, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        sources = snapshot(sources, 21)
        replacements = snapshot(replacements, 997)
        outputs = snapshot(outputs, 21)
        fresh = self.checked(sources, index, config, context)
        require(sources.keys() == outputs.keys())
        inputs = list(sources.values()) + list(replacements.values())
        for out in outputs.values():
            require(not any(_aliases(out, other) for other in inputs), 'Overlapping GNOSIA streams')
            inputs.append(out)
        patches = defaultdict(list)
        for key, body in replacements.items():
            member = fresh.member(key)
            file, start, prefix = member.state
            require(_size(body) == member.size and self.objects.read(body, 0, len(prefix)) == prefix,
                    'GNOSIA texture metadata or pixel extent changed')
            patches[file].append(Patch(start, start + member.size - len(prefix), body, len(prefix)))
        changes = {}
        for file in sorted(sources.keys()-set(HEADERS)):
            src, dst = sources[file], outputs[file]
            if file not in patches:
                for chunk in self.objects.blocks(src, 0, _size(src)):
                    _write(dst, chunk)
                continue
            ordered = sorted(patches[file], key=lambda patch: patch.start)
            with SpooledTemporaryFile(max_size=4*MIB) as buffer:
                self.bundle.rebuild_blocks(src, self.bundle.inspect(src).state, ordered, buffer)
                state = self.bundle.inspect(buffer).state
                changes[PurePosixPath(file).name] = (self.bundle.checksum(buffer, state), state.size)
                for chunk in self.objects.blocks(buffer, 0, state.size):
                    _write(dst, chunk)
        original = self.metadata(sources)
        updated = cat.update_set(*original, changes) if changes else original[1:]
        for path, data in zip(HEADERS, (original[0], *updated), strict=True):
            view.emit(outputs[path], data)
