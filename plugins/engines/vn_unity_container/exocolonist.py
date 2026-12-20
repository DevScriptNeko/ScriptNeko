# SPDX-License-Identifier: GPL-3.0-only
"""Windows 2021.2.15f1 Texture2D and Cubemap data for Exocolonist."""
from collections import Counter, defaultdict
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from pathlib import PurePosixPath
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext
from . import serialized, texture
from .archive import _aliases, _size, _write
from .bundle_textures import RangeReader, NodeStream
from .circus_storage import CONFIG, BLOCK, Patch
from .corpse_factory_texture import CorpseFactoryBc7
from .investigations_catalog import Catalog, parsed
from .mermaid_large import MermaidLargeBundle
from .naninovel_texture import NaninovelBlockTexture

UNITY = '2021.2.15f1'
ROOT = 'Exocolonist_Data/'
PLAYER = ROOT + 'data.unity3d'
AA = ROOT + 'StreamingAssets/aa/'
CAT = AA + 'catalog.json'
SET = AA + 'settings.json'
STANDALONE = AA + 'StandaloneWindows64/'
CFG = {'variant': 'exo-2021-2-local-graphics-v1'}
SER = {'variant': serialized.VARIANT, 'unity_version': UNITY}
NS = 'vn_unity_container:exocolonist-'
MiB = 1024**2


def check(ok, message='Unexpected Exocolonist graphics layout'):
    if not ok:
        raise GameAssetError('variant', message)


class Layout:
    unity_version = UNITY

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        check(unity_version == UNITY)
        return texture.describe(prefix, UNITY, size, allow_blocks=True, allow_bc7=True)


class Raw(Layout, NaninovelBlockTexture):
    codec_id, family, variant = NS + 'raw', 'raw', 'exo-raw-v1'


class BC1(Layout, NaninovelBlockTexture):
    codec_id, family, variant = NS + 'bc1', 'bc1', 'exo-bc1-v1'


class BC3(Layout, NaninovelBlockTexture):
    codec_id, family, variant = NS + 'bc3', 'bc3', 'exo-bc3-v1'


class BC7(Layout, CorpseFactoryBc7):
    codec_id, variant = NS + 'bc7', 'exo-bc7-v1'


IMAGES = (Raw, BC1, BC3, BC7)


class Storage(MermaidLargeBundle):
    def _decode(self, raw, expected, method, limit):
        # Both Unity LZ4 storage modes have the same decoding contract.
        return super()._decode(raw, expected, 3 if method == 2 else method, limit)

    def inspect(self, source, config=CONFIG):
        index = self._inspect(source, config, private_node_limit=512 * MiB)
        state = index.state
        player, position = self._string(source, 12)
        engine, _ = self._string(source, position)
        check((state.format, state.flags, player, engine) == (7, 67, b'5.x.x', UNITY.encode()))
        check(not any(state.metadata[:16] + state.header_padding + state.data_padding))
        check(state.expanded <= 1024 * MiB and all(
            b.flags in (0, 2, 3) and b.expanded <= BLOCK for b in state.blocks))
        return index


def describe(raw, size, cube):
    # A cubemap has six contiguous native faces sharing one texture record.
    # Only the two observed, single-level BC1 maps have this wire layout.
    check(len(raw) >= 92)
    at = (unpack_from('<I', raw)[0] + 7) & ~3
    tail = raw[at:]
    check(len(tail) >= 88)
    width, height, count, stripped, fmt, levels = unpack_from('<6I', tail, 8)
    if not width and not height:
        check(not cube and size == len(raw) and len(tail) == 104 and fmt in (1, 4)
              and (count, stripped, levels) == (0, 0, 1) and not any(tail[80:]))
        return None
    if cube:
        check(len(raw) == size and len(tail) == 208
              and (width, height, count, stripped, fmt, levels) == (2048, 2048, 2 * MiB, 0, 10, 1)
              and unpack_from('<II', tail, 40) == (6, 2) and tail[80:88] == bytes(8)
              and unpack_from('<II', tail, 96) == (12 * MiB, 25)
              and tail[104:132] == b'sharedassets3.assets.resS' + bytes(3)
              and tail[132:] == pack('<I', 6) + bytes(72))
        raw = raw[:at+40] + pack('<I', 1) + tail[44:96] + pack('<I', count) + tail[100:132]
        size = len(raw)
    layout = texture.describe(raw, UNITY, size, allow_blocks=True, allow_bc7=True,
                              allow_streaming_mipmaps=True)
    check(layout.native_format in (1, 3, 4, 5, 10, 12, 25))
    return layout


def envelope(layout):
    # Temporary inline, single-face view. No native object metadata is rewritten.
    w, h, n, f, m = (layout.width, layout.height, layout.byte_count,
                     layout.native_format, layout.mip_count)
    return bytes(12) + pack('<6I', w, h, n, 0, f, m) + bytes(8) + pack('<2I', 1, 2) + bytes(36) + pack('<I', n)


def emit(output, data):
    for offset in range(0, len(data), 65536):
        _write(output, data[offset:offset+65536])


class Package:
    api_version, version, can_write = 2, '1.0.0', True
    batch_read_api_version = 1
    codec_id = NS + 'graphics'

    def __init__(self, cancellation=None):
        self.bundle = Storage(cancellation)
        self.objects = serialized.SerializedArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        check(isinstance(config, Mapping) and dict(config) == CFG)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        check(type(context) is NativePackageContext)

    def catalogue(self, sources):
        check(len(sources) == 20 and {PLAYER, SET, CAT} <= set(sources))
        check(_size(sources[SET]) <= 4096 and _size(sources[CAT]) <= 2 * MiB)
        settings = parsed(self.objects.read(sources[SET], 0, _size(sources[SET])))
        check(isinstance(settings, dict) and settings.get('m_AddressablesVersion') == '1.19.18'
              and settings.get('m_buildTarget') == 'StandaloneWindows64'
              and settings.get('m_ExtraInitializationData') == []
              and settings.get('m_IsLocalCatalogInBundle') is False)
        locations = settings.get('m_CatalogLocations')
        check(type(locations) is list and len(locations) == 1 and type(locations[0]) is dict)
        loc = locations[0]
        check(loc.get('m_InternalId') == '{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.json'
              and loc.get('m_Dependencies') == []
              and loc.get('m_Provider') == 'UnityEngine.AddressableAssets.ResourceProviders.ContentCatalogProvider')
        catalog = Catalog(self.objects.read(sources[CAT], 0, _size(sources[CAT])))
        files = sorted(set(sources) - {PLAYER, SET, CAT})
        names = [PurePosixPath(f).name for f in files]
        options = catalog.targets(names)
        for file, name in zip(files, names, strict=True):
            check(file == STANDALONE + name and options[name].crc == 0
                  and options[name].size == _size(sources[file]))
        return catalog

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        self.catalogue(sources)
        counts, members, hashes = Counter(), [], []
        for i, (file, src) in enumerate(sorted(sources.items())):
            check(_size(src) <= 1024 * MiB)
            pin = sha256()
            for chunk in self.objects.blocks(src, 0, _size(src)):
                pin.update(chunk)
            hashes.append((file, pin.digest()))
            if file in (SET, CAT):
                continue
            index = self.bundle.inspect(src)
            reader = RangeReader(src, self.bundle, index)
            nodes = {n.name.decode('utf8'): n for n in index.state.nodes}
            ranges = []
            for j, node in enumerate(index.state.nodes):
                if node.flags != 4:
                    continue
                stream = NodeStream(reader, node)
                assets = self.objects.inspect(stream, SER)
                for obj in assets.state.records:
                    if obj.class_id not in (28, 89):
                        continue
                    off = assets.state.data_offset + obj.relative_offset
                    head = self.objects.read(stream, off, min(obj.size, 8192))
                    cube = obj.class_id == 89
                    layout = describe(head, obj.size, cube)
                    if layout is None:
                        check(node.name == b'resources.assets')
                        counts['empty'] += 1
                        continue
                    check(len(members) <= 1513)
                    counts['cube' if cube else 'texture'] += 1
                    size = layout.byte_count
                    faces = 6 if cube else 1
                    if layout.stream_path:
                        name = layout.stream_path.rsplit('/', 1)[-1]
                        check(layout.stream_path in (name, f'archive:/{node.name.decode("utf8")}/{name}'))
                        check(name in nodes and nodes[name].flags == 0 and
                              layout.stream_offset + faces * size <= nodes[name].size)
                        start = nodes[name].offset + layout.stream_offset
                    else:
                        check(not cube and layout.pixel_offset + size <= obj.size)
                        start = node.offset + off + layout.pixel_offset
                    family = {10: 'bc1', 12: 'bc3', 25: 'bc7'}.get(layout.native_format, 'raw')
                    prefix = envelope(layout)
                    for face in range(faces):
                        address = start + size * face
                        ranges.append((address, address + size))
                        key = f'f{i:02d}-n{j:02d}-o{obj.ordinal:06d}'
                        if cube:
                            key += f'-face{face}'
                        member = ArchiveMember(key, f'{family}/{key}.texture2d',
                                               len(prefix) + size, (file, address, prefix))
                        members.append(member)
            ranges.sort()
            check(ranges and all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])))
        check(counts == {'texture': 1501, 'cube': 2, 'empty': 35})
        return ArchiveIndex(self.codec_id, tuple(members), tuple(hashes))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        check(type(index) is ArchiveIndex and fresh == index and fresh.state == index.state
              and all(a.state == b.state for a, b in zip(fresh.members, index.members, strict=True)))
        return fresh

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def opened(_):
            yield output
        self.read_members(sources, index, (key,), opened, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        fresh = self.checked(sources, index, config, context)
        check(type(keys) is tuple and len(keys) == len(set(keys)))
        active = None
        for key in keys:
            member = fresh.member(key)
            file, start, prefix = member.state
            if file != active:
                src = sources[file]
                reader = RangeReader(src, self.bundle, self.bundle.inspect(src))
                active = file
            with open_output(key) as output:
                check(not any(_aliases(output, f) for f in sources.values()))
                _write(output, prefix)
                for off in range(0, member.size - len(prefix), 65536):
                    self.objects.check()
                    _write(output, reader.read(start + off, min(65536, member.size - len(prefix) - off)))

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.checked(sources, index, config, context)
        check(set(outputs) == set(sources))
        for i, out in enumerate(outputs.values()):
            check(not any(_aliases(out, f) for f in
                          (*sources.values(), *replacements.values(), *tuple(outputs.values())[:i])))
        changes, patches = {}, defaultdict(list)
        for key, body in replacements.items():
            member = fresh.member(key)
            file, start, header = member.state
            check(_size(body) == member.size and self.objects.read(body, 0, len(header)) == header)
            patches[file].append(Patch(start, start + member.size - len(header), body, len(header)))
        catalog = self.catalogue(sources)
        for file, src in sources.items():
            if file == CAT:
                continue
            out = outputs[file]
            if file not in patches:
                for block in self.objects.blocks(src, 0, _size(src)):
                    _write(out, block)
                continue
            state = self.bundle.inspect(src).state
            ordered = sorted(patches[file], key=lambda patch: patch.start)
            self.bundle.rebuild_blocks(src, state, ordered, out)
            if file.endswith('.bundle'):
                changes[PurePosixPath(file).name] = (0, out.tell())
        emit(outputs[CAT], catalog.update(changes))
