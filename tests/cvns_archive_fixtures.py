"""Generated CPZ1 archives; no proprietary names, payloads or runtime code."""

import struct


# Public native format constant from MIT GARbro ArcCPZ1.cs (morkt, 2018).
KEY = bytes.fromhex(
    "92cd97908cd78cd58b4b93fa9ad78cbf8cc98ceb8d698d8b8cd28cd68b6d8ce3"
    "8cfb8cd08cc88cf08bfe8caa8cf48b4b9c588cd396c88ccb8cce8cf38cd68b52")


def encrypt(raw, offset=0):
    return bytes((((value + 108) & 255) ^ KEY[(offset + i) % 64]) for i, value in enumerate(raw))


def decrypt(raw, offset=0):
    return bytes((((value ^ KEY[(offset + i) % 64]) - 108) & 255) for i, value in enumerate(raw))


def build_cpz(entries, *, aliases=None, gap=b"gap", tail=b"native tail", index_tail=b"index padding",
              name_padding=b"\xff\x80", opaque_header=0):
    """Entries are (name str|bytes, logical native blob); aliases map slots."""
    index = bytearray()
    fields = []
    for name, value in entries:
        encoded = name.encode("cp932") if isinstance(name, str) else name
        fields.append(len(index))
        index += (struct.pack("<6I", 25 + len(encoded) + len(name_padding), len(value), 0,
                              0, 0, 0)
                  + encoded + b"\0" + name_padding)
    index += index_tail
    payload, positions = bytearray(), []
    for _, value in entries:
        payload += gap
        positions.append((len(payload), len(value)))
        payload += encrypt(value)
    for slot, at in enumerate(fields):
        relative, length = positions[(aliases or {}).get(slot, slot)]
        struct.pack_into("<II", index, at + 4, length, relative)
    return (struct.pack("<4sIII", b"CPZ1", len(entries), len(index), opaque_header)
            + encrypt(index) + bytes(payload) + tail)


def fixture():
    return build_cpz([
        ("scene.bin", b"generated native blob\0\xff"),
        ("alias.bin", b"unused original alias storage"),
        ("image.bin", bytes(range(256))),
        ("empty.bin", b""),
    ], aliases={1: 0})


def index_bytes(raw):
    length = struct.unpack_from("<I", raw, 8)[0]
    return bytearray(decrypt(raw[16:16 + length]))


def with_index(raw, index):
    length = struct.unpack_from("<I", raw, 8)[0]
    assert length == len(index)
    return raw[:16] + encrypt(index) + raw[16 + length:]
