# SPDX-License-Identifier: GPL-3.0-only
"""Manual pre-import repair for two verified plaintext Marco SCNs.

This is deliberately not a format handler. A separate review step chooses
the real source locale, then approves individual French additions. Do not
feed automatic project exports or translation-memory suggestions to it.
"""
import struct
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit

from . import marco
from . import psb_plain as psb

_STOCK = {
    '7723dfd4c0601a6d4f05d386bb8ca77ed4fcb45e9c00d8865970316f8def23f3': ((0, 53),),
    '1b537ec75fd2b4d1be19ad574a69b1ab7fc990c4d6358094d9f5a2fa65d7bd4e': ((0, 245), (0, 246), (0, 247)),
}
_FORMAT = 'vn_kirikiri:marco-fr-review'


@dataclass(frozen=True)
class Review:
    digest: str
    source: str
    positions: tuple
    # (French display name or None, count of independent matching rows)
    witnesses: tuple
    target: str = 'fr'


def _need(condition):
    if not condition:
        raise FormatError('structure', 'Unconfirmed Marco French branch or source relation')


def _witness(rows, row):
    cells = row[2]
    _need([len(c) for c in cells] == [2, 3, 3, 3] and all(not c[2] for c in cells[1:])
          and all(marco._safe(c[1]) for c in cells) and row[1] == cells[0][0])
    names = [c[0] for c in cells]
    voiced = row[0] is not None
    if voiced:
        _need(row[3] and len(row[3]) == 1 and all(marco._speaker(row, c) for c in cells))
    else:
        _need(row[3] is None and all(name is None for name in names))
    # No names derived from filenames or voice identifiers. Match the complete
    # actor identity and all four existing display fields in this scene.
    donors = []
    for other in rows:
        branches = other[2]
        if (len(branches) != 5 or other[:2] != row[:2]
                or [c[0] for c in branches[:4]] != names):
            continue
        fr = branches[4]
        _need(len(fr) == 3 and fr[2] == '')
        if voiced:
            _need(marco._speaker(other, fr) and marco._speaker(row, fr))
        else:
            _need(fr[0] is None)
        donors.append(fr)
    _need(len(donors) >= 2 and len({fr[0] for fr in donors}) == 1)
    return donors[0], len(donors)


def _plan(raw, source):
    if type(source) is not str or source not in ('ja', 'en'):
        raise FormatError('config', 'Select Japanese or English as the review source')
    _need(type(raw) is bytes and 0 < len(raw) <= psb._MAX_FILE)
    digest = sha256(raw).hexdigest()
    positions = _STOCK.get(digest)
    if not positions:
        raise FormatError('snapshot', 'Only an unmodified SCN with confirmed French gaps can be reviewed')
    parsed = psb.parse(raw)
    # Force native validation of every branch and row before considering any
    # addition. An absent branch is different from a present empty translation.
    for _ in marco._cells(parsed.root):
        pass
    scenes = parsed.root['scenes']
    missing = tuple((i, j) for i, scene in enumerate(scenes)
                    for j, row in enumerate(scene.get('texts', ())) if len(row[2]) == 4)
    _need(missing == positions)
    lang = marco._LOCALES.index(source)
    units, evidence, donors = [], [], []
    for i, j in positions:
        rows = scenes[i]['texts']
        row = rows[j]
        cell = row[2][lang]
        donor, count = _witness(rows, row)
        key = f'{source}-to-fr-{digest}-s{i}-r{j}'
        units.append(Unit(key=key, source=str(cell[1]), order=len(units), speaker=marco._speaker(row, cell)))
        evidence.append((None if donor[0] is None else str(donor[0]), count))
        donors.append(donor)
    state = Review(digest, source, positions, tuple(evidence))
    return Document(_FORMAT, raw, tuple(units), state), parsed, donors


def review(raw, source):
    """Provide one language of actual source text, with *no* implied French text."""
    return _plan(raw, source)[0]


def _reference(index):
    width = max(1, (index.bit_length() + 7) // 8)
    return bytes([20 + width]) + index.to_bytes(width, 'little')


def _cell(donor, slot):
    # Reuse the confirmed display-name and empty auxiliary pool references.
    name = b'\x01' if donor[0] is None else _reference(donor[0].index)
    text = _reference(slot)
    # List tag followed by a three-element array of one-byte offsets.
    return (b'\x20\x0d\x03\x0d' + bytes([0, len(name), len(name) + len(text)])
            + name + text + _reference(donor[2].index))


def _extend(raw, node, edits, start, end):
    """Append a single cell per targeted language list, keeping original spans."""
    table = start + 1
    if type(node) is dict:
        _, table = psb._array(raw, table, end, len(node))
    offsets, base = psb._array(raw, table, end, len(node))
    if type(edits) is bytes:
        _need(type(node) is list and len(node) == 4)
        new_table = psb._encoded_array((*offsets, end - base), raw, table)
        return raw[start:table] + bytes(new_table) + raw[base:end] + edits
    # Preserve all aliases of untouched spans. Reject aliasing of a modified
    # container instead of editing any additional logical occurrence.
    keys = list(node) if type(node) is dict else range(len(node))
    counts = Counter(offsets)
    targets = {}
    for key in edits:
        offset = offsets[keys.index(key)]
        _need(counts[offset] == 1)
        targets[offset] = key
    order = sorted(counts)
    remap, body = {}, bytearray()
    for a, b in zip(order, order[1:] + [end - base]):
        remap[a] = len(body)
        if a in targets:
            key = targets[a]
            body.extend(_extend(raw, node[key], edits[key], base + a, base + b))
        else:
            body.extend(raw[base + a:base + b])
        _need(len(body) <= psb._MAX_FILE)
    new_table = psb._encoded_array([remap[o] for o in offsets], raw, table)
    return raw[start:table] + bytes(new_table) + bytes(body)


def _verify(output, before, pool, expected):
    fresh = psb.parse(output)
    _need(fresh.strings == tuple(pool))
    french = {unit.key: unit for unit in marco.parse(output, marco.config('fr')).units}
    for (i, j), (donor, slot) in expected.items():
        key = f'fr-scene-{i}-texts-{j}'
        row = fresh.root['scenes'][i]['texts'][j]
        _need(len(row[2]) == 5 and key in french)
        cell = row[2].pop()
        psb._check_tree(donor, cell, {1: slot})
        _need(french[key].source == pool[slot] and french[key].speaker == marco._speaker(row, donor))
    # After removing just the newly inserted cells from the temporary parse,
    # every native value and pre-existing pool reference must match exactly.
    psb._check_tree(before.root, fresh.root, None)


def supplement(doc, approvals):
    """Only explicit approvals add cells, even when identical to the source.

    To change a decision rebuild from the same immutable original SCN with
    the complete desired approval set. Empty approvals return the input bytes.
    """
    if type(doc) is not Document or type(doc.state) is not Review or type(approvals) is not dict:
        raise FormatError('snapshot', 'Expected a separate review and explicit French approvals')
    checked, parsed, donors = _plan(doc.raw, doc.state.source)
    if (doc.format_id != _FORMAT or type(doc.api_version) is not int or doc.api_version != 1
            or doc.diagnostics or doc.units != checked.units or doc.state != checked.state):
        raise FormatError('snapshot', 'The reviewed source or speaker evidence has changed')
    keys = {unit.key for unit in checked.units}
    if len(approvals) > len(keys) or any(type(k) is not str or k not in keys for k in approvals):
        raise FormatError('unknown_key', 'Unexpected French approval')
    if not approvals:
        return checked.raw
    edits, expected, pool = {}, {}, list(parsed.strings)
    for unit, pos, donor in zip(checked.units, checked.state.positions, donors, strict=True):
        if unit.key not in approvals:
            continue
        value = approvals[unit.key]
        if type(value) is not str or not marco._safe(value):
            raise FormatError('text', 'Expected a nonempty plain French translation')
        _need(len(pool) < psb._MAX_STRINGS)
        i, j = pos
        expected[pos] = donor, len(pool)
        edits.setdefault(i, {'texts': {}})['texts'][j] = {2: _cell(donor, len(pool))}
        pool.append(value)
    raw = checked.raw
    start, end = struct.unpack_from('<I', raw, 36)[0], struct.unpack_from('<I', raw, 16)[0]
    tree = _extend(raw, parsed.root, {'scenes': edits}, start, end)
    output = psb._assemble(raw, tuple(pool), tree)
    _verify(output, parsed, pool, expected)
    return output


def combine(doc, approvals, existing):
    """Canonical stock -> approved additions -> existing French edits.

    The regular edit list can never create new cells. A missing position may
    appear only under its distinct, digest-bound review key in approvals.
    """
    extended = supplement(doc, approvals)
    if type(existing) is not dict:
        raise FormatError('text', 'Expected explicit changes to existing French cells')
    if not existing:
        return extended
    settings = marco.config('fr')
    baseline = marco.parse(doc.raw, settings)
    original = {unit.key: unit for unit in baseline.units}
    if len(existing) > len(original) or any(type(k) is not str or k not in original for k in existing):
        raise FormatError('unknown_key', 'Only existing French cells may use ordinary translation keys')
    work = baseline if extended == doc.raw else marco.parse(extended, settings)
    # The standard writer preserves all other languages, split references,
    # control fields and speaker bindings. Drive it with existing keys only.
    return marco.render(work, existing, settings)


def _insertions(old, raw):
    """Extract candidate values for the exact stock gaps. Not proof of a replay."""
    digest = sha256(old).hexdigest()
    if digest not in _STOCK:
        return False
    after = psb.parse(raw)
    # Read the inserted text only. Never accept names, auxiliary fields, other
    # cell edits, or offset tables from the candidate as input to the writer.
    cells = {}
    for i, j in _STOCK[digest]:
        try:
            branches = after.root['scenes'][i]['texts'][j][2]
            if type(branches) is not list or len(branches) not in (4, 5):
                return False
            if len(branches) == 5:
                branch = branches[4]
                if type(branch) is not list or len(branch) != 3 or type(branch[1]) is not psb.String:
                    return False
                cells[i, j] = str(branch[1])
        except (KeyError, IndexError, TypeError):
            return False
    if not cells:
        return False
    # Choice of review language never changes the writer's deterministic output.
    doc = review(old, 'ja')
    edits = {unit.key: cells[pos] for unit, pos in zip(doc.units, doc.state.positions, strict=True)
             if pos in cells}
    return doc, edits, cells


def replay(old, raw):
    """Reproduce additions and ordinary FR edits on stock bytes before XP3 rebuild."""
    additions = _insertions(old, raw)
    if not additions:
        return False
    doc, edits, cells = additions
    settings = marco.config('fr')
    original = {u.key: u.source for u in marco.parse(old, settings).units}
    proposed = {u.key: u.source for u in marco.parse(raw, settings).units}
    expected = original.keys() | {f'fr-scene-{i}-texts-{j}' for i, j in cells}
    if proposed.keys() != expected:
        return False
    existing = {k: proposed[k] for k, value in original.items() if proposed[k] != value}
    return combine(doc, edits, existing) == raw
