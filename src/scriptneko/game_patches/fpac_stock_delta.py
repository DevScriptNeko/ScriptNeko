# SPDX-License-Identifier: GPL-3.0-only
"""Encode plain FPAC changes with local stock copy and XOR commands only."""

from bisect import bisect_right
from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC, MAX_BYTES, _xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream
from . import fpac_delta_layout as native


def directory_pairs(original, target, original_size, target_size):
    original.seek(0)
    target.seek(0)
    stock, old_start, _ = native.directory(original, original_size)
    edited, start, _ = native.directory(target, target_size)
    if (start != old_start or [(r.name, r.crc, bool(r.length)) for r in stock]
            != [(r.name, r.crc, bool(r.length)) for r in edited]):
        raise PatchError('invalid_outputs')
    physical_stock = sorted((r for r in stock if r.length), key=lambda row: row.offset)
    physical_target = sorted((r for r in edited if r.length), key=lambda row: row.offset)
    spans = [(0, start, 0)]
    old_end = new_end = start
    for base, changed in zip(physical_stock, physical_target, strict=True):
        if base.name != changed.name or base.offset - old_end != changed.offset - new_end:
            raise PatchError('invalid_outputs')
        if new_end < changed.offset:
            spans.append((new_end, changed.offset, old_end - new_end))
        aligned_size = min(base.length, changed.length)
        spans.append((changed.offset, changed.offset + aligned_size, base.offset - changed.offset))
        old_end, new_end = base.offset + base.length, changed.offset + changed.length
    if original_size - old_end != target_size - new_end:
        raise PatchError('invalid_outputs')
    if new_end < target_size:
        spans.append((new_end, target_size, old_end - new_end))
    return spans


def old_position(spans, stops, at, width, original_size):
    end = at + width
    best_at, best_overlap = min(at, original_size - width), 0
    index = bisect_right(stops, at)
    while index < len(spans):
        start, stop, move = spans[index]
        if start >= end:
            break
        overlap = min(stop, end) - max(start, at)
        if overlap > best_overlap:
            best_at, best_overlap = min(max(at + move, 0), original_size - width), overlap
        index += 1
    return best_at


def encode(original, target, output, original_size, output_size, checkpoint=lambda: None):
    if not 2 * BLOCK <= min(original_size, output_size) <= max(original_size, output_size) <= MAX_BYTES:
        raise PatchError('invalid_outputs')
    try:
        sections = directory_pairs(original, target, original_size, output_size)
    except (ValueError, OSError) as error:
        raise PatchError('invalid_outputs') from error
    end_offsets = [row[1] for row in sections]
    original.seek(0)
    stock = hash_stream(original, original_size, checkpoint)
    if stock['size'] != original_size:
        raise PatchError('source_changed')
    target.seek(0)
    digest = sha256()
    position = copied = xor = 0
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as wire:
        wire.write(MAGIC + pack('<QQ', original_size, output_size))
        while position < output_size:
            checkpoint()
            remaining = output_size - position
            width = BLOCK if remaining >= 2 * BLOCK else remaining
            assert BLOCK <= width <= CHUNK
            anchor = old_position(sections, end_offsets, position, width, original_size)
            original.seek(anchor)
            base, changed = original.read(width), target.read(width)
            if len(base) != width or len(changed) != width:
                raise PatchError('output_changed')
            digest.update(changed)
            if base == changed and width == BLOCK:
                wire.write(b'C' + pack('<QI', anchor, width))
                copied += width
            else:
                wire.write(b'X' + pack('<QI', anchor, width))
                wire.write(_xor(base, changed))
                xor += width
            position += width
        if target.read(1):
            raise PatchError('output_changed')
        wire.write(b'E')
    return dict(original_sha256=stock['sha256'], output_sha256=digest.hexdigest(),
                stock_copy_bytes=copied, stock_xor_bytes=xor, literal_bytes=0)


PROFILE = ('profile_trails_sky_1st:steam-windows-26315989-en', '1.0.0')
FILES = frozenset(('pac/steam/script_en.pac', 'pac/steam/table_en.pac', 'pac/steam/image_en.pac', 'pac/steam/misc.pac'))


WORLD_PROFILE = ('profile_trails_sky_1st:steam-windows-26315989-en-world-ui-common-graphics', '1.1.0')
WORLD_STOCK = {'pac/steam/image.pac': '48d5070e77d7f49ec950880212b002abd37a78a9339811cd347a12144063049b', 'pac/steam/image_en.pac': 'a2435e9c017eff5a76bb2593ea39f9e6383c1ea9377e05b6907446dfc5436f98', 'pac/steam/misc.pac': 'a76e0447d33921d528fd6cf59d7ac319a4d2a5d7a0d24e7c173b88886d32e84f', 'pac/steam/script_en.pac': 'b4ded5634e337c96ff4b03bcce095dff08bbb9a7f2e5d9ccde60b26b9fa61685', 'pac/steam/table_en.pac': '38d613c9f60afaa6b7169129494a4ced24bb9c525541488107a8232ace1c8370'}


JAPANESE_PROFILE = ('profile_trails_sky_1st:steam-windows-26315989-ja-native-localized-graphics', '1.0.0')
JAPANESE_STOCK = {'pac/steam/script.pac': '7a75ba7c8bc9e111dc16f66a2c62ef9416c3687a59a1dc62bdadf9ae8292c494', 'pac/steam/table.pac': 'f99860280307d494925625937bfa5cb81ef9ef69a67774be8e4010ed5b254d9c', 'pac/steam/misc.pac': 'a76e0447d33921d528fd6cf59d7ac319a4d2a5d7a0d24e7c173b88886d32e84f', 'pac/steam/image.pac': '48d5070e77d7f49ec950880212b002abd37a78a9339811cd347a12144063049b'}


def applies(profile, name, path):
    identity = (profile.get("profile_id"), profile.get("version"))
    if identity not in (WORLD_PROFILE, JAPANESE_PROFILE):
        return identity == PROFILE and name == path and name in FILES
    expected = JAPANESE_STOCK if identity == JAPANESE_PROFILE else WORLD_STOCK
    sources = profile.get("sources")
    if name != path or name not in expected or type(sources) is not list:
        raise PatchError("invalid_outputs")
    files = [file for source in sources for file in source.get("files", [source])]
    observed = {file.get("name"): file.get("sha256") for file in files}
    if len(files) != len(expected) or observed != expected:
        raise PatchError("invalid_outputs")
    return True
