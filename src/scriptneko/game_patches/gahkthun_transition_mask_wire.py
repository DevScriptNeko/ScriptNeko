# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative C/X transport for exact append-only XFL transition masks."""

from gzip import GzipFile
from hashlib import sha256
from struct import Struct, pack

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC, _xor
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError

NAME = 'grps.xfl'
PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-transition-masks', '1.5.0')
STOCK_SIZE = 141989614
STOCK_SHA = 'c3a87bd9c5fec18319d4dcccbbb04cec75490bb4fc038f1304bab1ad14cadab3'
HEADER = Struct('<4sII')
ROW = Struct('<32sII')
BMP = Struct('<2sIHHI')
DIB = Struct('<IiiHHIIiiII')
COUNT = 391
PIXELS = 1024 * 768
MASKS = frozenset(
    f'ef{index}.msk'.encode() for index in (*range(11, 51), *range(91, 100))
)


def require(allowed, error='invalid_outputs'):
    if not allowed:
        raise PatchError(error)


def mask_layout(raw):
    # Independently bind the editable container bytes at the patch boundary.
    require(len(raw) >= 56)
    magic, total, r1, r2, offset = BMP.unpack_from(raw)
    dib, w, h, planes, bpp, compression, counted, _, _, colors, important = DIB.unpack_from(raw, BMP.size)
    require(bpp in (8, 24, 32))
    step = bpp // 8
    require((magic, total, r1, r2, dib, w, h, planes, compression, important)
            == (b'BM', len(raw), 0, 0, 40, 1024, 768, 1, 0, 0)
            and offset == (1078 if step == 1 else 54)
            and colors in ((0, 256) if step == 1 else (0,))
            and counted == len(raw) - offset == PIXELS * step + 2 and raw[-2:] == b'\0\0')
    return offset, step


def directory(stream, size):
    head = exact(stream, 0, HEADER.size)
    signature, width, count = HEADER.unpack(head)
    require(signature == b'LB\x01\x00' and width == ROW.size * COUNT and count == COUNT)
    base = HEADER.size + width
    records = exact(stream, HEADER.size, width)
    entries = []
    for position in range(0, width, ROW.size):
        name, relative, length = ROW.unpack_from(records, position)
        absolute = base + relative
        require(0 < length and absolute + length <= size)
        entries.append((name, absolute, length))
    extents = sorted((offset, offset + length) for _, offset, length in entries)
    require(all(stop <= start for (_, stop), (start, _) in zip(extents, extents[1:])))
    return base, entries


def valid_mask_rebuild(before, after):
    offset, step = mask_layout(before)
    require(mask_layout(after) == (offset, step) and len(before) == len(after))
    require(before[-2:] == after[-2:])
    if step == 1:
        require(before[:54] == after[:54] and before[offset:] == after[offset:])
        require(all(before[54 + channel:offset:4] == after[54 + channel:offset:4] for channel in (1, 2, 3)))
        used = set(before[offset:-2])
        require(all(before[54 + i * 4] == after[54 + i * 4] for i in range(256) if i not in used))
    else:
        require(before[:offset] == after[:offset])
        require(all(before[offset + channel:-2:step] == after[offset + channel:-2:step]
                    for channel in range(1, step)))
    require(before != after)


def applies(profile, item, original, target):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE or item['name'] != NAME:
        return False
    require(item['name'] == item['path'] and item['original'] == {'size': STOCK_SIZE, 'sha256': STOCK_SHA})
    source_cursor, target_cursor = original.tell(), target.tell()
    try:
        _, old = directory(original, STOCK_SIZE)
        _, new = directory(target, item['output']['size'])
        return any(a[0].split(b'\0', 1)[0] in MASKS and a != b for a, b in zip(old, new, strict=True))
    finally:
        original.seek(source_cursor)
        target.seek(target_cursor)


def verify_layout(original, target, output_size, checkpoint):
    base, old = directory(original, STOCK_SIZE)
    end, new = directory(target, output_size)
    require(base == end)
    additions = []
    for (name, source, old_size), (after_name, destination, new_size) in zip(old, new, strict=True):
        require(name == after_name and old_size == new_size)
        if source == destination:
            continue
        checkpoint()
        require(name.split(b'\0', 1)[0] in MASKS and destination >= STOCK_SIZE and new_size <= 3145784)
        valid_mask_rebuild(exact(original, source, old_size), exact(target, destination, new_size))
        additions.append((destination, source, new_size))
    additions.sort()
    tail = STOCK_SIZE
    for destination, _, length in additions:
        require(tail == destination)
        tail += length
    require(bool(additions) and tail == output_size)
    return base, additions


def write(original, target, output, *, original_size, output_size, checkpoint=lambda: None):
    require(original.seek(0, 2) == original_size == STOCK_SIZE, 'source_changed')
    require(target.seek(0, 2) == output_size and STOCK_SIZE < output_size <= STOCK_SIZE + 49 * 3145784)
    stock = sha256()
    for at in range(0, STOCK_SIZE, CHUNK):
        checkpoint()
        stock.update(exact(original, at, min(CHUNK, STOCK_SIZE - at)))
    require(stock.hexdigest() == STOCK_SHA, 'source_changed')
    body, additions = verify_layout(original, target, output_size, checkpoint)
    spans = [(0, 0, STOCK_SIZE), *additions]
    index = position = copied = masked = 0
    result = sha256()
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as wire:
        wire.write(MAGIC + pack('<QQ', STOCK_SIZE, output_size))
        while position < output_size:
            checkpoint()
            width = BLOCK if output_size - position >= 2 * BLOCK else output_size - position
            end = position + width
            changed = exact(target, position, width)
            anchored = []
            while index < len(spans):
                destination, source, count = spans[index]
                overlap = max(0, min(end, destination + count) - max(position, destination))
                aligned = source + position - destination
                if overlap and 0 <= aligned <= STOCK_SIZE - width:
                    anchored.append((overlap, aligned))
                if destination + count > end:
                    break
                index += 1
            # A block spanning two appended members chooses its largest exact-layout stock overlap.
            anchor = max(anchored, default=(0, STOCK_SIZE - width))[1]
            before = exact(original, anchor, width)
            if position < STOCK_SIZE and end > body:
                left, right = max(position, body), min(end, STOCK_SIZE)
                require(exact(original, left, right - left) == changed[left - position:right - position],
                        'output_changed')
            result.update(changed)
            if width == BLOCK and before == changed:
                wire.write(b'C' + pack('<QI', anchor, width))
                copied += width
            else:
                wire.write(b'X' + pack('<QI', anchor, width))
                wire.write(_xor(before, changed))
                masked += width
            position = end
        wire.write(b'E')
    return {'original_sha256': stock.hexdigest(), 'output_sha256': result.hexdigest(),
            'stock_copy_bytes': copied, 'stock_xor_bytes': masked, 'literal_bytes': 0,
            'appended_masks': len(additions)}
