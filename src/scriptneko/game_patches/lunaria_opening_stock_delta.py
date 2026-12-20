# SPDX-License-Identifier: GPL-3.0-only
"""Bind LUNARiA loose opening changes to the exact stock files using SNDP v2."""

from itertools import zip_longest

from scriptneko.adapters.game_patch_lunaria_openings import SLOTS, matching, slots_for
from scriptneko.adapters.lunaria_opening_webm import MAX_FILE, OPENINGS, Opening, verify_prepared_opening
from scriptneko.game_assets.contracts import GameAssetError

from .errors import PatchError
from .lunaria_packet_delta import encode


def applies(profile, name, path):
    return matching(profile) and name == path and name in SLOTS


def extents(original, target, checkpoint, *, prepared_max_file=MAX_FILE):
    before = Opening(original, checkpoint)
    after = Opening(target, checkpoint, max_file=prepared_max_file)
    codec_bytes = len(before.codec_private)
    spans = [(original.tell() - codec_bytes, target.tell() - codec_bytes, codec_bytes)]
    old_headers, new_headers = before.size - codec_bytes, after.size - codec_bytes
    for stock, revised in zip_longest(before.packets(), after.packets()):
        if stock is None or revised is None:
            raise PatchError('invalid_outputs')
        old_headers -= len(stock.payload)
        new_headers -= len(revised.payload)
        # Opening.packets yields after reading the payload and before moving
        # to the next element. Its two streams are independent and pinned.
        if stock.payload == revised.payload:
            size = len(stock.payload)
            spans.append((original.tell() - size, target.tell() - size, size))
    if not 0 < new_headers <= old_headers + 16 * 1024:
        raise PatchError('invalid_outputs')
    return spans


def write(original, target, output, *, name, source, result, checkpoint, profile=None):
    checkpoint = checkpoint or (lambda: None)
    size, groups, cap = slots_for(profile)[name]
    if source != {'size': size, 'sha256': OPENINGS[name][0]} or not 0 < result['size'] <= cap:
        raise PatchError('invalid_outputs')
    try:
        verify_prepared_opening(original, target, name, tuple(groups), checkpoint, exact=False, prepared_max_file=max(MAX_FILE, cap))
        spans = extents(original, target, checkpoint, prepared_max_file=max(MAX_FILE, cap))
    except GameAssetError:
        raise
    except (ValueError, OSError) as exc:
        raise PatchError('invalid_outputs') from exc
    if sum(length for _, _, length in spans) * 10 < size * 9:
        raise PatchError('invalid_outputs')
    witness = encode(original, target, output, size, result['size'], spans, checkpoint, max_output=max(cap, 119_999_999))
    if (witness['original_sha256'] != source['sha256'] or witness['output_sha256'] != result['sha256']
            or witness['stock_copy_bytes'] * 10 < size * 7 or witness['literal_bytes'] != 0):
        raise PatchError('invalid_outputs')
    return witness
