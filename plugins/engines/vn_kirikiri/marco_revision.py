# SPDX-License-Identifier: GPL-3.0-only
"""Validate a previously edited Marco SCN against its original language track."""
from hashlib import sha256
import struct

from scriptneko.sdk import FormatError

from . import marco, marco_fr, marco_ruby, psb_plain as psb


def _check(ok):
    if not ok:
        raise FormatError('structure', 'Not an independently reproducible Marco revision')


def _resplit(old, output, expected, paths):
    """Prove a second pool split using only authorized display paths.

    Two identical references edited separately can land in different physical
    slots than when both are edited at once. Rebuild the proposed pool and
    offsets from the original tree. Never accept candidate command bytes,
    redundant pool entries, cross-slot aliases or edits to paths outside scope.
    """
    base = psb.parse(old)
    proposed = psb.parse(output)
    target = psb.parse(expected)
    count = len(base.strings)
    _check(count <= len(proposed.strings) <= count + len(paths))
    counts = [0] * count
    psb._occurrences(base.root, counts)
    pool = list(base.strings) + [None] * (len(proposed.strings) - count)
    owners = {}
    updates = {}
    budget = 0
    for path in paths:
        a, b, goal = base.root, proposed.root, target.root
        for key in path:
            a, b, goal = a[key], b[key], goal[key]
        _check(type(a) is type(b) is type(goal) is psb.String)
        budget += len(goal)
        _check(budget <= 4 * psb._MAX_FILE and b == goal)
        i, j = a.index, b.index
        _check(j == i or j >= count)
        _check(owners.setdefault(j, i) == i)
        pool[j] = str(goal)
        counts[i] -= 1
        if i != j:
            cursor = updates
            for key in path[:-1]:
                cursor = cursor.setdefault(key, {})
            cursor[path[-1]] = j
    _check(None not in pool and all(not n or pool[i] == base.strings[i] for i, n in enumerate(counts)))
    _check(all(i in owners for i in owners.values() if not counts[i]))
    _check(tuple(pool) == proposed.strings)
    tree = None
    if updates:
        start = struct.unpack_from('<I', old, 36)[0]
        end = struct.unpack_from('<I', old, 16)[0]
        tree = psb._retarget(old, base.root, updates, start, end)
    _check(psb._assemble(old, pool, tree) == output)


def verify(old, raw, language):
    """An SCN can only change in the selected language. Replay every value."""
    if language == 'fr' and (additions := marco_fr._insertions(old, raw)):
        # Reconstruct only the confirmed cells, never the surrounding tree.
        # Later edits may have split aliases in a different order than combine().
        review, approvals, _ = additions
        old = marco_fr.supplement(review, approvals)
    ruby = language == 'ja' and sha256(old).hexdigest() == marco_ruby._STOCK_PATCH_SCN
    impl = marco_ruby if ruby else marco
    cfg = impl.config(language)
    before, after = (impl.parse(data, cfg) for data in (old, raw))
    _check(len(before.units) == len(after.units))
    changes = {}
    for a, b in zip(before.units, after.units, strict=True):
        _check((a.key, a.speaker) == (b.key, b.speaker))
        if a.source != b.source:
            changes[a.key] = b.source
    expected = impl.render(before, changes, cfg) if changes else old
    if raw != expected:
        state = before.state.source if ruby else before.state
        paths = set(state.paths)
        for pos, path in enumerate(state.paths):
            if state.percents[pos] or state.ruby[pos]:
                paths.add((*path[:-1], 3))
                if state.ruby[pos]:
                    paths.add((*path[:-1], 2))
        try:
            _resplit(old, raw, expected, sorted(paths))
        except (KeyError, IndexError, TypeError) as error:
            raise FormatError('structure', 'Changed Marco scene layout') from error
