"""Generated early PAZ data; contains no game payloads or extractor code."""

import struct


def negate(value):
    return bytes((-byte) & 255 for byte in value)


def build_paz(entries, *, aliases=None, gap=b"gap", tail=b"native tail"):
    """Entries are (name: str|bytes, logical bytes); aliases map slot to slot."""
    index = bytearray(struct.pack("<I", len(entries)))
    fields = []
    for name, _ in entries:
        index += (name.encode("cp932") if isinstance(name, str) else name) + b"\0"
        fields.append(len(index))
        index += bytes(24)
    payload = bytearray()
    positions = []
    for slot, (_, value) in enumerate(entries):
        payload += gap
        position = 4 + len(index) + len(payload)
        positions.append((position, len(value)))
        payload += negate(value)
    for slot, field in enumerate(fields):
        position, length = positions[(aliases or {}).get(slot, slot)]
        struct.pack_into("<QIIII", index, field, position, length, length, length, 0)
    return struct.pack("<I", len(index)) + negate(index) + bytes(payload) + tail


def fixture():
    return build_paz([
        ("scene.sc", b"generated scene\0\xff"),
        ("alias.sc", b"unindexed original alias storage"),
        ("image.png", bytes(range(256))),
        ("empty.bin", b""),
    ], aliases={1: 0})


def index_bytes(raw):
    length = struct.unpack_from("<I", raw)[0]
    return bytearray(negate(raw[4:4 + length]))


def with_index(raw, index):
    length = struct.unpack_from("<I", raw)[0]
    assert length == len(index)
    return raw[:4] + negate(index) + raw[4 + length:]
