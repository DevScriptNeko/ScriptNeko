"""Independent bounded PE icon-resource writer. SPDX-License-Identifier: GPL-3.0-only.

Wire facts: Microsoft PE format and RT_ICON/RT_GROUP_ICON documentation.
Only the unsigned x64 runtime's numeric three-level resource layout is supported.
No executable is run and no external library is needed by the frozen runtime.
"""
import struct
import zlib

from .errors import PatchError

SIZES = (16, 24, 32, 48, 64, 128, 256)
MAX_PREFIX = 8 * 1024**2
MAX_RESOURCES = 4 * 1024**2


def _need(value):
    if not value:
        raise PatchError('icon_runtime_unsupported')


def _align(value, alignment):
    return (value + alignment - 1) // alignment * alignment


def _layout(raw, *, customized=False):
    _need(type(raw) is bytes and 512 <= len(raw) <= MAX_PREFIX and raw[:2] == b'MZ')
    pe = struct.unpack_from('<I', raw, 60)[0]
    _need(64 <= pe <= len(raw) - 264 and raw[pe:pe + 4] == b'PE\0\0')
    machine, count = struct.unpack_from('<HH', raw, pe + 4)
    optional_size = struct.unpack_from('<H', raw, pe + 20)[0]
    optional = pe + 24
    _need(machine == 0x8664 and 1 <= count < 96 and optional_size == 240
          and struct.unpack_from('<H', raw, optional)[0] == 0x20b
          and struct.unpack_from('<I', raw, optional + 108)[0] == 16)
    table = optional + optional_size
    _need(table + count * 40 <= len(raw))
    section_alignment, file_alignment = struct.unpack_from('<II', raw, optional + 32)
    header_size = struct.unpack_from('<I', raw, optional + 60)[0]
    _need(512 <= file_alignment <= 65536 and not file_alignment & (file_alignment - 1)
          and max(file_alignment, 4096) <= section_alignment <= 65536
          and not section_alignment & (section_alignment - 1)
          and table + count * 40 <= header_size <= len(raw) and header_size % file_alignment == 0)
    directories = optional + 112
    _need(struct.unpack_from('<II', raw, directories + 32) == (0, 0))  # Never invalidate a signed file.
    sections = []
    for index in range(count):
        name, virtual_size, address, size, offset = struct.unpack_from('<8sIIII', raw, table + index * 40)
        _need((customized or name.rstrip(b'\0') != b'.snicon') and size <= len(raw) - offset
              and size % file_alignment == 0
              and (not size or offset >= header_size and offset % file_alignment == 0)
              and address % section_alignment == 0 and address + max(size, virtual_size) < 2**32)
        sections.append((address, virtual_size, offset, size))
    physical = sorted((o, o + s) for _, _, o, s in sections if s)
    virtual = sorted((a, a + max(v, s)) for a, v, _, s in sections)
    _need(all(a[1] <= b[0] for a, b in zip(physical, physical[1:]))
          and all(a[1] <= b[0] for a, b in zip(virtual, virtual[1:])))
    image_size = struct.unpack_from('<I', raw, optional + 56)[0]
    _need(image_size % section_alignment == 0 and image_size >= _align(header_size, section_alignment)
          and image_size >= _align(max(end for _, end in virtual), section_alignment))
    return pe, optional, table, count, directories, section_alignment, file_alignment, header_size, tuple(sections)


def _resources(raw, layout):
    directories, sections = layout[4], layout[8]
    root_rva, extent = struct.unpack_from('<II', raw, directories + 16)
    _need(16 <= extent <= MAX_RESOURCES)
    def location(address, size):
        matches = [offset + address - base for base, _, offset, count in sections
                   if base <= address and size <= count - (address - base)]
        _need(len(matches) == 1)
        return matches[0]
    root = location(root_rva, extent)
    seen, leaves, headers, total = set(), {}, {}, 0
    def tree(relative, path):
        nonlocal total
        _need(len(path) < 3 and relative not in seen and 0 <= relative <= extent - 16)
        seen.add(relative)
        position = root + relative
        header = raw[position:position + 16]
        named, count = struct.unpack_from('<HH', header, 12)
        _need(named == 0 and 1 <= count <= 256 and relative + 16 + count * 8 <= extent)
        headers[path] = header[:12]
        identifiers = []
        for index in range(count):
            identifier, target = struct.unpack_from('<II', raw, position + 16 + index * 8)
            _need(identifier < 65536 and identifier not in identifiers)
            identifiers.append(identifier)
            key = path + (identifier,)
            if len(key) < 3:
                _need(target & 0x80000000)
                tree(target & 0x7fffffff, key)
            else:
                _need(not target & 0x80000000 and target <= extent - 16)
                address, size, page, reserved = struct.unpack_from('<4I', raw, root + target)
                _need(0 < size <= MAX_RESOURCES)
                at = location(address, size)
                total += size
                _need(total <= MAX_RESOURCES and len(leaves) < 4096)
                leaves[key] = (raw[at:at + size], page, reserved)
        _need(identifiers == sorted(identifiers))
    tree(0, ())
    _need((14, 1) in headers and all(key[1] == 1 for key in leaves if key[0] == 14)
          and any(key[0] == 3 for key in leaves))
    return leaves, headers


def _png(raw, dimension):
    _need(type(raw) is bytes and 45 <= len(raw) <= 512 * 1024
          and raw[:8] == b'\x89PNG\r\n\x1a\n')
    position, compressed, kinds = 8, bytearray(), []
    while position < len(raw):
        _need(position + 12 <= len(raw))
        size = struct.unpack_from('>I', raw, position)[0]
        _need(size <= len(raw) - position - 12 and len(kinds) < 128)
        kind = raw[position + 4:position + 8]
        body = raw[position + 8:position + 8 + size]
        _need(zlib.crc32(kind + body) & 0xffffffff == struct.unpack_from('>I', raw, position + 8 + size)[0])
        if kind == b'IHDR':
            _need(not kinds and body == struct.pack('>IIBBBBB', dimension, dimension, 8, 6, 0, 0, 0))
        elif kind == b'IDAT':
            _need(kinds and kinds[-1] in (b'IHDR', b'IDAT'))
            compressed.extend(body)
        elif kind == b'IEND':
            _need(size == 0 and kinds and kinds[-1] == b'IDAT')
        else:
            _need(False)
        kinds.append(kind)
        position += size + 12
    _need(kinds[-1] == b'IEND')
    decoder = zlib.decompressobj()
    maximum = dimension * (dimension * 4 + 1)
    filtered = decoder.decompress(bytes(compressed), maximum + 1)
    _need(len(filtered) == maximum and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail
          and all(filtered[at] <= 4 for at in range(0, maximum, dimension * 4 + 1)))


def customize_prefix(prefix, images):
    """Return a new PE prefix; the caller separately preserves the whole CArchive."""
    try:
        _need(type(images) is tuple and len(images) == len(SIZES))
        for dimension, raw in zip(SIZES, images, strict=True):
            _png(raw, dimension)
        _need(sum(map(len, images)) <= 1024**2)
        layout = _layout(prefix)
        pe, optional, table, count, directories, section_align, file_align, header_size, sections = layout
        slot = table + count * 40
        _need(slot + 40 <= min(header_size, min(offset for _, _, offset, size in sections if size))
              and prefix[slot:slot + 40] == bytes(40))
        old, headers = _resources(prefix, layout)
        leaves = {key: value for key, value in old.items() if key[0] not in (3, 14)}
        languages = sorted({key[2] for key in old if key[0] in (3, 14)})
        group = struct.pack('<HHH', 0, 1, len(SIZES)) + b''.join(
            struct.pack('<BBBBHHIH', size % 256, size % 256, 0, 0, 1, 32, len(raw), index)
            for index, (size, raw) in enumerate(zip(SIZES, images, strict=True), 1))
        for language in languages:
            leaves[(14, 1, language)] = (group, 0, 0)
            for index, raw in enumerate(images, 1):
                leaves[(3, index, language)] = (raw, 0, 0)
        paths = sorted({key[:depth] for key in leaves for depth in range(3)})
        # Bound duplicate-language payloads and all directory/padding overhead
        # before constructing the output resource bytearray.
        _need(len(leaves) <= 4096 and sum(len(raw) + 19 for raw, _, _ in leaves.values())
              + sum(16 + 8 * len({key[len(path)] for key in leaves if key[:len(path)] == path})
                    for path in paths) <= MAX_RESOURCES)
        data = bytearray()
        positions = {}
        for path in paths:
            children = sorted({key[len(path)] for key in leaves if key[:len(path)] == path})
            positions[path] = len(data)
            data.extend(headers.get(path, bytes(12)) + struct.pack('<HH', 0, len(children)) + bytes(len(children) * 8))
        data_positions = {}
        for key in sorted(leaves):
            data_positions[key] = len(data)
            data.extend(bytes(16))
        image_size = struct.unpack_from('<I', prefix, optional + 56)[0]
        _need(image_size % section_align == 0)
        address = max(image_size, _align(max(a + max(v, s) for a, v, _, s in sections), section_align))
        for key, (raw, page, reserved) in sorted(leaves.items()):
            data.extend(bytes((-len(data)) % 4))
            struct.pack_into('<4I', data, data_positions[key], address + len(data), len(raw), page, reserved)
            data.extend(raw)
        _need(len(data) <= MAX_RESOURCES)
        for path in paths:
            children = sorted({key[len(path)] for key in leaves if key[:len(path)] == path})
            for index, identifier in enumerate(children):
                child = path + (identifier,)
                target = positions[child] | 0x80000000 if len(child) < 3 else data_positions[child]
                struct.pack_into('<II', data, positions[path] + 16 + index * 8, identifier, target)
        offset, raw_size = _align(len(prefix), file_align), _align(len(data), file_align)
        _need(address + _align(len(data), section_align) < 2**32 and offset + raw_size <= MAX_PREFIX)
        result = bytearray(prefix)
        result.extend(bytes(offset - len(result)) + data + bytes(raw_size - len(data)))
        struct.pack_into('<H', result, pe + 6, count + 1)
        initialized = struct.unpack_from('<I', result, optional + 8)[0]
        _need(initialized + raw_size < 2**32)
        struct.pack_into('<I', result, optional + 8, initialized + raw_size)
        struct.pack_into('<I', result, optional + 56, address + _align(len(data), section_align))
        struct.pack_into('<I', result, optional + 64, 0)
        struct.pack_into('<II', result, directories + 16, address, len(data))
        struct.pack_into('<8sIIIIIIHHI', result, slot, b'.snicon\0', len(data), address,
                         raw_size, offset, 0, 0, 0, 0, 0x40000040)
        result = bytes(result)
        # Reparse independently structured output before it reaches a file writer.
        updated = _layout(result, customized=True)
        fresh, _ = _resources(result, updated)
        _need(fresh == leaves and all(fresh[key] == value for key, value in old.items() if key[0] not in (3, 14)))
        return result
    except PatchError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, struct.error, zlib.error, OverflowError) as error:
        raise PatchError('icon_runtime_unsupported') from error
