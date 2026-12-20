"""Generated PSB3 test data; no game-derived bytes or external tools."""
from dataclasses import dataclass
import struct
import zlib


@dataclass(frozen=True)
class Resource:
    index: int


@dataclass(frozen=True)
class Raw:
    encoded: bytes


def _array(values):
    values = tuple(values)
    count_width = max(1, (len(values).bit_length() + 7) // 8)
    width = max(1, (max(values, default=0).bit_length() + 7) // 8)
    return (bytes((12 + count_width,)) + len(values).to_bytes(count_width, "little")
            + bytes((12 + width,)) + b"".join(v.to_bytes(width, "little") for v in values))


def _names(names):
    trie = {}
    for name in names:
        branch = trie
        for value in name.encode("utf-8"):
            branch = branch.setdefault(value, {})
    parents, bases, used = {0: 0}, {}, {0}
    leaves = {}

    def assign(branch, parent, prefix=b""):
        base = 1
        while any(base + value in used for value in branch):
            base += 1
        bases[parent] = base
        for value in branch:
            node = base + value
            used.add(node)
            parents[node] = parent
        for value, child in branch.items():
            node = base + value
            path = prefix + bytes((value,))
            leaves[path] = node
            assign(child, node, path)

    assign(trie, 0)
    indexes = []
    for name in names:
        terminal = 1
        while terminal in used:
            terminal += 1
        used.add(terminal)
        parents[terminal] = leaves[name.encode("utf-8")]
        indexes.append(terminal)
    count = max(used) + 1
    return (_array(bases.get(i, 0) for i in range(count))
            + _array(parents.get(i, 0) for i in range(count)) + _array(indexes))


def psb_fixture(root, resources=()):
    """Encode the ordinary PSB value subset needed by portable codec tests."""
    names, strings = [], []

    def collect(value):
        if isinstance(value, dict):
            for name, child in value.items():
                if name not in names:
                    names.append(name)
                collect(child)
        elif isinstance(value, (tuple, list)):
            for child in value:
                collect(child)
        elif isinstance(value, str) and value not in strings:
            strings.append(value)

    collect(root)

    def encode(value):
        if isinstance(value, Raw):
            return value.encoded
        if value is None:
            return b"\x01"
        if type(value) is bool:
            return bytes((3 if value else 2,))
        if type(value) is int:
            if value == 0:
                return b"\x04"
            width = next(w for w in range(1, 9) if -(1 << (8 * w - 1)) <= value < (1 << (8 * w - 1)))
            return bytes((4 + width,)) + value.to_bytes(width, "little", signed=True)
        if type(value) is float:
            return b"\x1f" + struct.pack("<d", value)
        if isinstance(value, Resource):
            width = max(1, (value.index.bit_length() + 7) // 8)
            return bytes((24 + width,)) + value.index.to_bytes(width, "little")
        if isinstance(value, str):
            index = strings.index(value)
            width = max(1, (index.bit_length() + 7) // 8)
            return bytes((20 + width,)) + index.to_bytes(width, "little")
        children = list(value.values()) if isinstance(value, dict) else list(value)
        parts = [encode(child) for child in children]
        offsets, position = [], 0
        for part in parts:
            offsets.append(position)
            position += len(part)
        if isinstance(value, dict):
            return b"\x21" + _array(names.index(key) for key in value) + _array(offsets) + b"".join(parts)
        return b"\x20" + _array(offsets) + b"".join(parts)

    names_data = _names(names)
    entries = encode(root)
    string_offsets, string_data = [], bytearray()
    for value in strings:
        string_offsets.append(len(string_data))
        string_data.extend(value.encode("utf-8") + b"\0")
    strings_table = _array(string_offsets)
    offsets, lengths, chunks = [], [], bytearray()
    for value in resources:
        offsets.append(len(chunks))
        lengths.append(len(value))
        chunks.extend(value)
    offsets_table, lengths_table = _array(offsets), _array(lengths)
    entry_offset = 44 + len(names_data)
    string_offset = entry_offset + len(entries)
    string_data_offset = string_offset + len(strings_table)
    chunk_offset = string_data_offset + len(string_data)
    length_offset = chunk_offset + len(offsets_table)
    chunk_data_offset = length_offset + len(lengths_table)
    values = struct.pack("<8I", 44, 44, string_offset, string_data_offset, chunk_offset,
                         length_offset, chunk_data_offset, entry_offset)
    header = b"PSB\0" + struct.pack("<HH", 3, 0) + values + struct.pack("<I", zlib.adler32(values))
    return b"".join((header, names_data, entries, strings_table, string_data,
                     offsets_table, lengths_table, chunks))


def tlg5_fixture(width=4, height=3, pixels=None, *, wrapped=False, metadata=b""):
    """Independent literal-plane TLG5 fixture with native BGRA predictors."""
    pixels = pixels if pixels is not None else bytes((17, 42, 83, 255)) * (width * height)
    assert len(pixels) == width * height * 4
    channels, block_height = 4, 4
    def pixel(x, y, channel):
        if x < 0 or y < 0:
            return 0
        return pixels[(y * width + x) * 4 + (2, 1, 0, 3)[channel]]
    blocks = []
    for start in range(0, height, block_height):
        planes = [bytearray() for _ in range(channels)]
        for y in range(start, min(start + block_height, height)):
            for x in range(width):
                residuals = [(pixel(x, y, c) - pixel(x - 1, y, c) - pixel(x, y - 1, c)
                              + pixel(x - 1, y - 1, c)) & 255 for c in range(channels)]
                residuals[0] = (residuals[0] - residuals[1]) & 255
                residuals[2] = (residuals[2] - residuals[1]) & 255
                for c, value in enumerate(residuals):
                    planes[c].append(value)
        blocks.append(b"".join(b"\x01" + struct.pack("<I", len(plane)) + plane for plane in planes))
    raw = (b"TLG5.0\0raw\x1a" + bytes((channels,)) + struct.pack("<III", width, height, block_height)
           + b"".join(struct.pack("<I", len(block)) for block in blocks) + b"".join(blocks))
    return b"TLG0.0\0sds\x1a" + struct.pack("<I", len(raw)) + raw + metadata if wrapped else raw
