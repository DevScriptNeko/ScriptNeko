# SPDX-License-Identifier: GPL-3.0-only
"""Exact-stock C/X transport for the three qualified LUNARiA PAK carriers."""

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from plugins.vn_luca.archive import LucaPakCodec
from plugins.vn_luca.loopers_pak import HASH_IMAGE_CONFIG, LoopersPak
from plugins.vn_luca.lunaria_movie_bank import EXTRA_PROFILES, split
from plugins.vn_luca.loopers_webm_timing import CLUSTER, SIMPLE_BLOCK, elements, vint
from plugins.vn_luca.voice_story import ARCHIVE as SCRIPT_CONFIG


PROFILE = ('profile_lunaria_mvt_referenced:windows-local-native-authored-en-confirmed-motion', '1.7.1')
SCRIPT = 'files/SCRIPT.PAK'
IMAGE = 'files/image/MANUAL_DECK.PAK'
MOVIES = 'files/image/BGMOVIE.PAK'
STOCK = {
    SCRIPT: (1_674_672, '0f62b5a506c002ffdd2e52346f9bb3f455898c4d5fe7fc3f202484660ee399b5'),
    IMAGE: (15_519_744, 'f0b408dbb64c0b5214f5d8b422daed7ea558b8b9787cf835032be3bb4af61741'),
    MOVIES: (138_217_472, '65eae862f88cae444267a597bcc8dd89b3414eda05962a3e732a9a4e325a155d'),
}
ADMITTED = {701, 702, 703, 704, 705, 707, 708, 709, 710, 711, 712, 714, 715, 716, 717,
            718, 719, 720, 721, 722, 723}


def applies(profile, item):
    return (profile['profile_id'], profile['version']) in EXTRA_PROFILES and item['name'] == item['path'] in STOCK


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def packet_spans(carrier):
    # The prepared host has already authenticated this MVT/WebM subset.
    _, data = split(memoryview(carrier))
    base = len(carrier) - len(data)
    _, segment = elements(data, 0, len(data))
    for cluster, start, end in elements(data, *segment[1:]):
        if cluster != CLUSTER:
            continue
        for tag, position, stop in elements(data, start, end):
            if tag == SIMPLE_BLOCK:
                _, offset = vint(data, position, stop)
                yield offset + 3 + base, stop + base


def packet_copies(original, target, before, after, checkpoint):
    left = exact(original, before.offset, before.length)
    right = exact(target, after.offset, after.length)
    require(left[:30] == right[:30])
    left_view, right_view = memoryview(left), memoryview(right)
    for (start, stop), (first, end) in zip(packet_spans(left), packet_spans(right), strict=True):
        checkpoint()
        if left_view[start:stop] == right_view[first:end]:
            yield before.offset + start, after.offset + first, stop - start


def ranges_for(original, target, name, checkpoint):
    codec, config = (LucaPakCodec(), SCRIPT_CONFIG) if name == SCRIPT else (LoopersPak(), HASH_IMAGE_CONFIG)
    old, new = codec.inspect(original, config).state, codec.inspect(target, config).state
    header = bytearray(old.metadata)
    require(len(header) == len(new.metadata) and old.size < new.size and old.size > len(header)
            and len(old.members) == len(new.members))
    copies = [(len(header), len(header), old.size - len(header))]
    current = old.size
    changed = 0
    for old_member, new_member in zip(old.members, new.members, strict=True):
        checkpoint()
        before, after = old_member.state, new_member.state
        require((old_member.key, old_member.name) == (new_member.key, new_member.name))
        if before == after:
            continue
        expected = (current + old.block_size - 1) // old.block_size * old.block_size
        require(after.offset == expected and after.length > 0 and before.offset > 0
                and not any(exact(target, current, expected - current)))
        if name == MOVIES:
            require(before.native_id in ADMITTED)
        if name == MOVIES and before.native_id in {702, 718, 719, 720, 721, 723}:
            copies.extend(packet_copies(original, target, before, after, checkpoint))
        table = old.table_at + 8 * before.ordinal
        header[table:table + 8] = new.metadata[table:table + 8]
        if old.checksum_at is not None:
            checksum = old.checksum_at + 8 * before.ordinal
            header[checksum:checksum + 8] = new.metadata[checksum:checksum + 8]
        current = after.offset + after.length
        changed += 1
    padded = (current + old.block_size - 1) // old.block_size * old.block_size
    require(changed and new.size == padded and header == new.metadata
            and not any(exact(target, current, padded - current)))
    return tuple(copies)


def write(item, original, target, output, checkpoint):
    name = item['name']
    size, pin = STOCK[name]
    require(item['original'] == {'size': size, 'sha256': pin}
            and size < item['output']['size'] <= min(256 * 1024**2, size + 128 * 1024**2))
    try:
        copies = ranges_for(original, target, name, checkpoint)
    except ValueError as error:
        if getattr(error, 'code', None) in {'cancelled', 'shutdown'}:
            raise
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, output, size, item['output']['size'], copies, checkpoint)
    require(result['original_sha256'] == pin and result['output_sha256'] == item['output']['sha256']
            and result['literal_bytes'] == 0 and result['stock_copy_bytes'] > 0)
    return result
