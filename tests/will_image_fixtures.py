"""Own generated WIPF bytes; no native game payloads or external encoder."""
import struct


def wip_literal(samples):
    tokens = [(True, bytes((value,))) for value in samples] + [(False, b'\0\0')]
    result = bytearray()
    for start in range(0, len(tokens), 8):
        group = tokens[start:start + 8]
        result.append(sum(int(literal) << bit for bit, (literal, _) in enumerate(group)))
        result.extend(b''.join(value for _, value in group))
    return bytes(result)


def wipf(bpp=24, *, frames=2, palette_tail=227, duplicate_palette=False, colored_palette=False):
    """Two differently sized frames, signed origins and opaque descriptor data."""
    header = bytearray(struct.pack('<4sHH', b'WIPF', frames, bpp))
    payloads = []
    for index in range(frames):
        width, height = 4 + index % 2, 3
        pixels = width * height
        if bpp == 24:
            samples = bytes((30 + index % 200,)) * pixels + bytes((70,)) * pixels + bytes((110,)) * pixels
            palette = b''
        else:
            palette = bytearray(b''.join(
                bytes((value, (value + 77) & 255, 255 - value, palette_tail)) if colored_palette
                else bytes((value, value, value, palette_tail)) for value in range(256)))
            if duplicate_palette:
                palette[4 * 10:4 * 11] = palette[4 * 9:4 * 10]
            samples = bytes(range(pixels))
        packed = wip_literal(samples)
        header.extend(struct.pack('<IIiiII', width, height, -17 + index, 100 + index,
                                  1 if index == 0 else 0xAABBCCDD, len(packed)))
        payloads.append(bytes(palette) + packed)
    return bytes(header) + b''.join(payloads)
