"""Generated, inert native RealLive images; no copyrighted game payloads."""
import struct


def bgr(pixels):
    return b''.join(pixels[i + 2:i + 3] + pixels[i + 1:i + 2] + pixels[i:i + 1]
                    for i in range(0, len(pixels), 4))


def bgra(pixels):
    return b''.join(pixels[i + 2:i + 3] + pixels[i + 1:i + 2] + pixels[i:i + 1] + pixels[i + 3:i + 4]
                    for i in range(0, len(pixels), 4))


def literal(data, unit=1, *, msb=False):
    """Independent all-literal token writer, without importing production code."""
    output = bytearray()
    for offset in range(0, len(data), unit * 8):
        group = data[offset:offset + unit * 8]
        count = len(group) // unit
        output.append(((1 << count) - 1) << (8 - count) if msb else (1 << count) - 1)
        output.extend(group)
    return bytes(output)


def g00_stream(data, *, rgb=False, padding=b'\0'):
    encoded = literal(data, 3 if rgb else 1) + padding
    return struct.pack('<II', len(encoded) + 8, len(data) // 3 * 4 if rgb else len(data)) + encoded


def g00_type0(width=4, height=3, pixels=None):
    pixels = bytes((10, 20, 30, 255)) * (width * height) if pixels is None else pixels
    return struct.pack('<BHH', 0, width, height) + g00_stream(bgr(pixels), rgb=True)


def block(chips, width=8, height=6):
    header = bytearray(b'\xa5' * 116)
    if chips:
        x = min(p[0] for p in chips)
        y = min(p[1] for p in chips)
        w = max(p[0] + p[2] for p in chips) - x
        h = max(p[1] + p[3] for p in chips) - y
    else:
        x, y, w, h = -1, -1, 1, 1
    struct.pack_into('<HH8i', header, 0, 1, len(chips), x, y, w, h, 3, -2, width, height)
    result = bytes(header)
    for x, y, width, height, pixels in chips:
        native = bytearray(b'\x5a' * 92)
        struct.pack_into('<HHBxHH', native, 0, x, y, 1, width, height)
        native[5] = 0xE9  # Opaque native padding, not a 16-bit mask flag.
        result += bytes(native) + bgra(pixels)
    return result


def g00_type2(*, alias=False, empty=False):
    first = block([(2, 1, 3, 2, bytes((21, 42, 63, 127)) * 6),
                   (3, 2, 1, 1, bytes((91, 82, 73, 0)))])
    second = block([(0, 0, 2, 2, bytes((4, 5, 6, 255)) * 4)])
    count = 5 if empty else 2
    gap = b'opaque-index-gap'
    start = 4 + count * 8 + len(gap)
    entries = [(start, len(first)),
               (start, -len(first)) if alias else (start + len(first), len(second))]
    regions = [(0, 0, 7, 5, 3, -2), (8, 0, 15, 5, 3, -2)]
    pool = first + (b'' if alias else second)
    if empty:
        zero = block([], 4, 3)
        entries += [(start + len(pool), 0), (start + len(pool), len(zero)), (0, 0)]
        regions += [(0, 6, 7, 11, 0, 0), (8, 6, 11, 8, 0, 0), (0, 0, 0, 0, 0, 0)]
        pool += zero
    expanded = struct.pack('<I', count) + b''.join(struct.pack('<Ii', *entry) for entry in entries)
    expanded += gap + pool + b'opaque-expanded-tail'
    return (struct.pack('<BHHI', 2, 16, 12, count)
            + b''.join(struct.pack('<6i', *region) for region in regions) + g00_stream(expanded))


def pdt10(*, mask=True, width=4, height=3, pixels=None):
    pixels = bytes((40, 60, 80, 113 if mask else 255)) * (width * height) if pixels is None else pixels
    color = literal(bgr(pixels), 3, msb=True) + b'opaque-color-padding'
    alpha = literal(pixels[3::4], msb=True) + b'opaque-mask-padding' if mask else b''
    header = bytearray(b'PDT10\0\0\0' + bytes(24))
    struct.pack_into('<III', header, 8, 32 + len(color) + len(alpha), width, height)
    header[20:28] = b'opaque!!'
    struct.pack_into('<I', header, 28, 32 + len(color) if mask else 0)
    return bytes(header) + color + alpha
