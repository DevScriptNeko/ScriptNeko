# SPDX-License-Identifier: GPL-3.0-only
"""Replay one language of an original Nora scene, including the JA subset."""
from hashlib import sha256

from scriptneko.sdk import FormatError

from . import marco_revision, nora, nora_matched, nora_single

_MATCHED = '8d6f519793ed254fc7819cfdffa1ee3813bf7db7cc79901933ef73ca038ca383'


def _check(ok):
    if not ok:
        raise FormatError('structure', 'Unexpected Nora revision, speaker or language')


def _paths(before, matched):
    if matched:
        groups = nora_single.parse(before.raw, nora_single.config()).state.groups
        for path, first, end in groups:
            if nora_matched._RANGES.get((path[1], path[3])) == (first, end):
                yield (*path, 2)
                if end - first == 3:
                    yield (*path, 7)
                    yield (*path, 8)
    else:
        for path, _, aux, _ in before.state.groups:
            yield path
            yield from aux


def verify(name, old, raw, language):
    matched = sha256(name.encode()).hexdigest() == _MATCHED
    _check(matched == nora_single.is_stock(old))
    if matched:
        _check(language == 'ja')
        impl, cfg = nora_matched, nora_matched.config()
    else:
        impl, cfg = nora, nora.config(language)
    before, after = (impl.parse(data, cfg) for data in (old, raw))
    _check(len(before.units) == len(after.units))
    changes = {}
    for a, b in zip(before.units, after.units, strict=True):
        _check((a.key, a.speaker) == (b.key, b.speaker))
        if a.source != b.source:
            changes[a.key] = b.source
    expected = impl.render(before, changes, cfg) if changes else old
    if raw != expected:
        # Successive edits to a shared string can split slots in another order.
        # Reconstruct the entire tree from the original, including derived text.
        try:
            marco_revision._resplit(old, raw, expected, tuple(_paths(before, matched)))
        except (KeyError, IndexError, TypeError) as error:
            raise FormatError('structure', 'Changed Nora scene layout') from error
