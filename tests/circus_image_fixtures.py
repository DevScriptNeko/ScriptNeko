"""Own generated CRXG sample pixels and native filters; no game payloads."""
import struct
import zlib


def pixels(depth=1, width=4, height=5):
    return bytes(value for y in range(height) for x in range(width)
                 for value in ((17 + 23 * x + y) & 255, (53 + x + 31 * y) & 255,
                               (109 + 41 * x + 3 * y) & 255,
                               (71 * x + 47 * y) & 255 if depth else 255))


def channel_rle(values):
    result = bytearray()
    at = 0
    while at < len(values):
        value = values[at]
        result.append(value)
        at += 1
        if at < len(values) and values[at] == value:
            count = 0
            while at + count < len(values) and values[at + count] == value and count < 255:
                count += 1
            result.extend((value, count))
            at += count
    return bytes(result)


def crx(depth=1, width=4, height=5, *, filters=None, x=0, y=0, rgba=None):
    rgba = pixels(depth, width, height) if rgba is None else rgba
    assert len(rgba) == width * height * 4
    assert depth in (0, 1)
    pixel = 3 + depth
    rows = []
    for row in range(height):
        samples = bytearray()
        for column in range(width):
            at = (row * width + column) * 4
            r, g, b, a = rgba[at:at + 4]
            samples.extend((255 - a, b, g, r) if depth else (b, g, r))
        rows.append(samples)
    filters = filters if filters is not None else tuple(i % 5 for i in range(height))
    assert len(filters) == height
    expanded = bytearray()
    for row, control in enumerate(filters):
        expanded.append(control)
        source = rows[row]
        if control == 4:
            for channel in range(pixel):
                expanded.extend(channel_rle(source[channel::pixel]))
        else:
            assert control == 0 or row > 0
            for at, value in enumerate(source):
                previous = 0
                if control == 0 and at >= pixel:
                    previous = source[at - pixel]
                elif control == 1:
                    previous = rows[row - 1][at]
                elif control == 2 and at >= pixel:
                    previous = rows[row - 1][at - pixel]
                elif control == 3 and at < len(source) - pixel:
                    previous = rows[row - 1][at + pixel]
                expanded.append((value - previous) & 255)
    return struct.pack('<4shhHHHHhH', b'CRXG', x, y, width, height, 2, 1, depth, 0) + zlib.compress(expanded)


def with_stream(raw, expanded):
    return raw[:20] + zlib.compress(expanded)
