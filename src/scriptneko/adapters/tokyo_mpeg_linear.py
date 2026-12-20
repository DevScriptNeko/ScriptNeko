# SPDX-License-Identifier: GPL-3.0-only
"""Sequential movie comparison over frozen non-overlapping physical extents."""
from itertools import chain

from scriptneko.game_assets.contracts import GameAssetError


BLOCK = 1024 * 1024


def _check(condition, reason, code="invalid"):
    if not condition:
        raise GameAssetError(code, reason)


def compare_structure(stock, candidate, facts, check):
    """Permit only the encoded picture spans and the low 3 bits of header tails."""
    stock.seek(0)
    candidate.seek(0)
    position = 0
    changed = False
    hints = iter(facts["picture_last_header_byte_mask_f8"])
    header = next(hints, None)
    size = facts["size"]
    extents = chain(facts["physical_picture_ranges"], ((size, size),))
    for first, end in extents:
        _check(position <= first <= end <= size, "Invalid Tokyo Babel reviewed MPEG extent", "lineage")
        _check(header is None or header >= first, "Invalid Tokyo Babel picture header extent", "lineage")
        remaining = first - position
        while remaining:
            check()
            count = min(BLOCK, remaining)
            old, new = stock.read(count), candidate.read(count)
            _check(len(old) == count and old == new, "Prepared Tokyo Babel movie changes immutable MPEG bytes")
            remaining -= count
        width = end - first
        while width:
            check()
            count = min(BLOCK, width)
            old, new = stock.read(count), candidate.read(count)
            _check(len(old) == len(new) == count, "Prepared Tokyo Babel movie is truncated")
            while header is not None and header < first + count:
                tail = header - first
                _check((old[tail] ^ new[tail]) & 0xf8 == 0, "Prepared Tokyo Babel movie changes temporal reference or VBV bits")
                header = next(hints, None)
            changed = changed or old != new
            width -= count
            first += count
        position = end
    _check(header is None and not stock.read(1) and not candidate.read(1),
           "Tokyo Babel MPEG layout exceeded verified bounds")
    _check(changed, "Prepared Tokyo Babel movie contains no picture edit")
