# SPDX-License-Identifier: GPL-3.0-only
"""Verify an append-only MPK rebuild before producing a stock-relative delta."""
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError

from plugins.vn_mages_container.archive import ALIGNMENT, HEADER_SIZE
from plugins.vn_mages_container.zlib_archive import MpkZlibArchiveCodec, ZLIB_VARIANT

ARCHIVE = MpkZlibArchiveCodec()
CONFIG = {'variant': ZLIB_VARIANT}


def append_only_span(stock, target, admitted):
    original = ARCHIVE.inspect(stock, CONFIG).state
    rebuilt = ARCHIVE.inspect(target, CONFIG).state
    if (original.header != rebuilt.header or len(original.entries) != len(rebuilt.entries)
            or original.size >= rebuilt.size):
        raise PatchError('invalid_outputs')
    position = original.size
    changes = 0
    for before, after, member in zip(original.entries, rebuilt.entries, original.members, strict=True):
        if before == after:
            continue
        aligned = (position + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
        if (not admitted(member.name) or before.raw[:8] != after.raw[:8]
                or before.raw[32:] != after.raw[32:] or after.offset != aligned
                or any(exact(target, position, aligned - position))):
            raise PatchError('invalid_outputs')
        position = aligned + after.stored
        changes += 1
    directory_end = HEADER_SIZE + len(original.directory)
    if not changes or position != rebuilt.size or directory_end >= original.size:
        raise PatchError('invalid_outputs')
    # The receiver verifies the entire stock SHA and every retained byte is
    # compared again by the stock-relative encoder before the wire is accepted.
    return (directory_end, directory_end, original.size - directory_end),


def write_delta(stock, target, output, *, admitted, original_sha256, output_sha256, checkpoint):
    spans = append_only_span(stock, target, admitted)
    original_size = stock.seek(0, 2)
    output_size = target.seek(0, 2)
    result = encode(stock, target, output, original_size, output_size, spans, checkpoint)
    if (result['original_sha256'] != original_sha256 or result['output_sha256'] != output_sha256
            or result['literal_bytes'] != 0 or not result['stock_copy_bytes']):
        raise PatchError('invalid_outputs')
    return result
