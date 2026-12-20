"""Generated hnfn XP3 fixtures; no proprietary files or native code."""
from dataclasses import replace
import struct
import zlib

from plugins.kirikiri import archive
from plugins.kirikiri.wagamama_names import native_hash
from test_kirikiri_archive import fixture, chunk

SYNTHETIC_MARKER = b'generated-wagamama-warning-fingerprint-only'


def hnfn(name, checksum):
    encoded = name.encode('utf-16le')
    return chunk(b'hnfn', struct.pack('<IH', checksum, len(encoded) // 2) + encoded + b'\0\0')


def named_fixture(names=('Scenario/Story.ks.scn', 'image/例.png'), *, same_checksum=True):
    checksums = [12345 if same_checksum else n + 12345 for n in range(len(names))]
    def metadata(slot, values):
        return [chunk(b'adlr', struct.pack('<I', checksums[slot])) if v[:4] == b'adlr' else v for v in values]
    raw = fixture([(native_hash(n), [(b'opaque-' + bytes((i,)), False)]) for i,n in enumerate(names)],
                  opaque=False, metadata=metadata)
    # Replace the active generated index, preserving its ordinary independent
    # payloads and known v2 chain; no production archive writer is used.
    position = struct.unpack_from('<Q', raw, 32)[0]
    flags, packed, unpacked = struct.unpack_from('<BQQ', raw, position)
    assert flags == 1
    directory = zlib.decompress(raw[position + 17:position + 17 + packed])
    assert len(directory) == unpacked
    extra = b''.join(hnfn(n,c) for n,c in zip(names,checksums))
    directory = extra + directory
    compressed = zlib.compress(directory)
    return raw[:position] + struct.pack('<BQQ',1,len(compressed),len(directory)) + compressed


def cipher_fixture(files, *, split=1000, marker=True):
    """Own generated payloads, paired real Adler IDs and mixed segment storage."""
    from plugins.kirikiri.wagamama_cx import transform
    checksums = [zlib.adler32(raw) for _name, raw in files]
    values = []
    for (name, plain), checksum in zip(files, checksums):
        encoded = transform(plain, checksum)
        parts = [(encoded[:split], True)]
        if len(encoded) > split:
            parts.append((encoded[split:], False))
        values.append((native_hash(name), parts))

    def metadata(slot, native):
        return [chunk(b'adlr', struct.pack('<I', checksums[slot])) if v[:4] == b'adlr' else v for v in native]

    raw = fixture(values, opaque=False, metadata=metadata)
    at = struct.unpack_from('<Q', raw, 32)[0]
    flags, packed, original = struct.unpack_from('<BQQ', raw, at)
    assert flags == 1
    directory = zlib.decompress(raw[at+17:at+17+packed])
    assert len(directory) == original
    prefix = b''.join(hnfn(name,checksum) for (name,_),checksum in zip(files,checksums))
    directory = prefix + (chunk(b'File', SYNTHETIC_MARKER) if marker else b'') + directory
    compressed = zlib.compress(directory)
    return raw[:at] + struct.pack('<BQQ',1,len(compressed),len(directory)) + compressed


def psb2_from_generated_v3(raw):
    assert raw[:8] == b'PSB\0\x03\0\0\0'
    offsets = struct.unpack_from('<8I', raw, 8)
    return b'PSB\0\x02\0\0\0' + struct.pack('<8I', *[v-4 for v in offsets]) + raw[44:]
