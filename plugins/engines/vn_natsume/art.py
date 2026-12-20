# SPDX-License-Identifier: GPL-3.0-only
"""Natsume Yujincho exact Windows 2022.3.51f1. Static file access only."""

from dataclasses import replace
from plugins.vn_unity_container.snapshot import same
import struct
from zlib import crc32
from tempfile import SpooledTemporaryFile
from scriptneko.sdk import ArchiveMember, GameAssetError
from plugins.vn_unity_container import nosleep_complete as ns, texture, serialized
from plugins.vn_unity_container.archive import _write, _size, _aliases
from plugins.vn_unity_container.circus_storage import CONFIG, Patch
from plugins.vn_unity_container.mermaid_large import MermaidLargeBundle
from plugins.vn_unity_container.bundle_textures import RangeReader, NodeStream

UNITY = "2022.3.51f1"
SER = {"variant": serialized.VARIANT, "unity_version": UNITY}
NS = "vn_natsume:"
MiB = 1024**2


def need(ok):
    if not ok:
        raise GameAssetError(
            "layout", "Unexpected Natsume Yujincho native data, bounds or edit"
        )


def read(src, at, n):
    need(0 <= n <= 256 * MiB and 0 <= at <= _size(src) - n)
    src.seek(at)
    raw = b"".join(src.read(min(n - i, 65536)) for i in range(0, n, 65536))
    need(len(raw) == n)
    return raw


def emit(stream, data):
    for i in range(0, len(data), 65536):
        _write(stream, data[i : i + 65536])


class Layout:
    unity_version = UNITY

    @staticmethod
    def describe_texture(prefix, version, size):
        need(version == UNITY)
        # 2022.3 field layout validated against every serialized texture.
        item = texture.describe(
            prefix,
            "2022.3.62f2",
            size,
            allow_blocks=True,
            allow_bc7=True,
            allow_streaming_mipmaps=True,
        )
        return replace(item, unity_version=UNITY)


class Raw(Layout, ns.NoSleepAllRaw):
    codec_id = NS + "raw"
    variant = "natsume-raw-v1"


class Bc1(Layout, ns.NoSleepAllBc1):
    codec_id = NS + "bc1"
    variant = "natsume-bc1-v1"


class Bc3(Layout, ns.NoSleepAllBc3):
    codec_id = NS + "bc3"
    variant = "natsume-bc3-v1"


class Bc7(Layout, ns.NoSleepAllBc7):
    codec_id = NS + "bc7"
    variant = "natsume-bc7-v1"


IMAGES = (Raw, Bc1, Bc3, Bc7)


class Storage(MermaidLargeBundle):
    storage_read_limit = 4 * MiB

    @staticmethod
    def engine_version(player, engine):
        need((player, engine) == (b"5.x.x", UNITY.encode()))
        return (2022, 3, 51)

    def _decode(self, raw, expected, method, limit):
        return super()._decode(raw, expected, 3 if method == 2 else method, limit)

    def inspect(self, src, config=CONFIG):
        index = self._inspect(src, config, private_node_limit=4 * 1024 * MiB)
        s = index.state
        player, i = self._string(src, 12)
        engine, _ = self._string(src, i)
        need((s.format, s.flags, player, engine) == (8, 579, b"5.x.x", UNITY.encode()))
        need(
            not any(s.metadata[:16] + s.header_padding + s.data_padding)
            and s.expanded <= 2048 * MiB
        )
        need(
            all(
                b.flags in (0, 2, 3) and b.expanded <= self.storage_read_limit
                for b in s.blocks
            )
        )
        return index

    def crc(self, src, index):
        value = 0
        for b in index.state.blocks:
            value = crc32(self.block(src, b), value)
        return value


def imagefmt(cls):
    return {"variant": cls.variant, "unity_version": UNITY}


class Art:
    """Fixed-size texture projections; the outer package pins file hashes."""

    def __init__(self, cancellation=None):
        self.b = Storage(cancellation)
        self.s = serialized.SerializedArchiveCodec(cancellation)

    def inspect(self, src, file, ordinal):
        need(type(file) == str and type(ordinal) == int and 0 <= ordinal <= 9999)
        outer = self.b.inspect(src)
        reader = RangeReader(src, self.b, outer)
        nodes = {node.name.decode(): node for node in outer.state.nodes}
        ranges = []
        members = []
        for j, node in enumerate(outer.state.nodes):
            if node.flags != 4:
                continue
            stream = NodeStream(reader, node)
            index = self.s.inspect(stream, SER)
            for m in index.members:
                r = m.state
                if r.class_id != 28:
                    continue
                start = index.state.data_offset + r.relative_offset
                x = read(stream, start, min(2048, r.size))
                p = 4 + ((struct.unpack_from("<I", x)[0] + 3) & ~3)
                need(p + 16 <= len(x))
                if struct.unpack_from("<II", x, p + 8) == (0, 0):
                    continue
                lay = Layout.describe_texture(x, UNITY, r.size)
                header = lay.prefix[:-4] + struct.pack("<I", lay.byte_count)
                fam = {10: "bc1", 12: "bc3", 25: "bc7"}.get(lay.native_format, "raw")
                if lay.stream_path:
                    leaf = lay.stream_path.rsplit("/", 1)[-1]
                    need(leaf in nodes)
                    resource = nodes[leaf]
                    need(
                        resource.flags == 0
                        and lay.stream_offset + lay.byte_count <= resource.size
                    )
                    addr = resource.offset + lay.stream_offset
                else:
                    addr = node.offset + start + lay.pixel_offset
                key = f"art-f{ordinal:04d}-s{j:02d}-o{r.ordinal:06d}"
                ranges.append((addr, addr + lay.byte_count))
                if lay.width * lay.height >= 32 * MiB:
                    need(
                        lay.native_format == 12
                        and lay.mip_count == 1
                        and lay.width % 4 == 0
                        and lay.height % 1024 == 0
                    )
                    count = lay.width * 1024
                    clip = bytearray(header)
                    struct.pack_into("<II", clip, p + 12, 1024, count)
                    struct.pack_into("<I", clip, len(clip) - 4, count)
                    for i in range(lay.height // 1024):
                        k = key + f"-p{i:02d}"
                        members.append(
                            ArchiveMember(
                                k,
                                f"{fam}/{k}.texture2d",
                                len(header) + count,
                                (
                                    "img",
                                    file,
                                    addr + i * count,
                                    bytes(clip),
                                    lay.native_format,
                                    ordinal,
                                ),
                            )
                        )
                else:
                    members.append(
                        ArchiveMember(
                            key,
                            f"{fam}/{key}.texture2d",
                            len(header) + lay.byte_count,
                            ("img", file, addr, header, lay.native_format, ordinal),
                        )
                    )
        ranges.sort()
        need(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])))
        return tuple(members)

    def crc(self, src):
        return self.b.crc(src, self.b.inspect(src))

    def reader(self, src):
        return RangeReader(src, self.b, self.b.inspect(src))

    def read(self, src, m, out, reader=None):
        need(not _aliases(src, out))
        if reader is None:
            reader = self.reader(src)
        kind, file, at, header, t, ordinal = m.state
        need(kind == "img")
        emit(out, header)
        n = m.size - len(header)
        for chunk in reader.iter_range(at, n):
            _write(out, chunk)

    def rebuild(self, src, changes, out):
        need(not _aliases(src, out))
        outer = self.b.inspect(src)
        patches = []
        if changes:
            m = changes[0][0]
            members = {i.key: i for i in self.inspect(src, m.state[1], m.state[-1])}
            for member, body in changes:
                need(member.key in members and not _aliases(out, body))
                ref = members.pop(member.key)
                need(same(ref, member))
                _, file, at, header, t, ordinal = ref.state
                need(_size(body) == ref.size and read(body, 0, len(header)) == header)
                patches.append(
                    Patch(at, at + ref.size - len(header), body, len(header))
                )
        # Output may be write-only. Re-open the proposed stream before emitting it.
        with SpooledTemporaryFile(max_size=4 * MiB) as tmp:
            self.b.rebuild_blocks(
                src, outer.state, sorted(patches, key=lambda p: p.start), tmp
            )
            check = self.b.inspect(tmp)
            need(outer.state.nodes == check.state.nodes)
            result = (self.b.crc(tmp, check), _size(tmp))
            for chunk in self.s.blocks(tmp, 0, result[1]):
                _write(out, chunk)
            return result
