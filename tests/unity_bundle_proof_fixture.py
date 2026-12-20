"""Generated native fixtures only. SPDX-License-Identifier: GPL-3.0-only."""
import struct

from plugins.vn_unity_container.bundle_textures import UnityTextureBundleCodec
from plugins.vn_unity_container.lz4_block import literals
from test_rewrite_unity_serialized import fixture, texture


class OriginalCodec(UnityTextureBundleCodec):
    """Uncached full-validator oracle, using the same current native parser."""

    def checked(self, source, index, config):
        return self._checked_uncached(source, index, config)


def owned_bundle(objects_per_group):
    version = '2022.3.17f1'
    data, records = bytearray(b'OWNED-PREFIX'), []
    for group in range(50):
        rows = [(-(ordinal + 1) if ordinal % 2 else ordinal + 1,
                 28 if ordinal == 0 and group < 44 else 1,
                 texture(unity_version=version) if ordinal == 0 and group < 44 else b'Owned opaque body')
                for ordinal in range(objects_per_group)]
        raw, _, _ = fixture(rows, version=22, unity_version=version)
        records.append((len(data), len(raw), 'owned-' + str(group) + '.assets'))
        data += raw + b'OWNED-GAP'
    encoded = literals(bytes(data))
    metadata = bytes(16) + struct.pack('>iIIHi', 1, len(data), len(encoded), 2 | 0x40, len(records))
    for offset, count, name in records:
        metadata += struct.pack('>qqI', offset, count, 4) + name.encode() + b'\0'
    packed = literals(metadata)
    header = b'UnityFS\0' + struct.pack('>I', 8) + b'5.x.x\0' + version.encode() + b'\0'
    field = len(header)
    header += struct.pack('>QIII', 0, len(packed), len(metadata), 0x40 | 2)
    header += bytes(-len(header) % 16)
    output = bytearray(header + packed + encoded)
    struct.pack_into('>Q', output, field, len(output))
    return bytes(output)
