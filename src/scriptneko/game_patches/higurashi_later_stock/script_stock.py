# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative proposal for the exact Higurashi Ch. 5–8 MGSC carriers."""

from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from plugins.vn_mgscript.compiled import MAX_BYTES
from scriptneko.game_patches import delta, delta_shifted_xor, midblock_shrink, midblock_window
from scriptneko.game_patches import short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError

ROSTER_PIN = '9b0e10afd0695cc086c6bf23b91fa7bdb8d53ae9277fbc1c17cbae9f4216f8c9'
ROSTER_BYTES = Path(__file__).with_name('stock-mgsc-roster.json').read_bytes()
require(sha256(ROSTER_BYTES).hexdigest() == ROSTER_PIN, 'source_changed')
TITLES = json.loads(ROSTER_BYTES)['titles']
IDENTITIES = {item: (chapter, locale) for chapter in TITLES.values() for item, locale in chapter['identities'].items()}
SHORT_DIALECTS = (short_stock_delta, short_resize_stock_delta, midblock_window, midblock_shrink)
ALGORITHMS = [delta.ALGORITHM] + [item.ALGORITHM for item in SHORT_DIALECTS]
BLOCK = delta.BLOCK


@dataclass(frozen=True, slots=True)
class Decision:
    name: str
    stock_size: int
    stock_sha256: str
    target_size: int
    target_sha256: str
    algorithm: str
    block_shape: str


def native_slot(profile, name, path):
    require(profile.get('version') == '1.0.0', 'unsupported_script_profile')
    entry = IDENTITIES.get(profile.get('profile_id'))
    require(entry is not None, 'unsupported_script_profile')
    chapter, locale = entry
    require(name == path and name in chapter['carriers'], 'unsupported_script_carrier')
    return chapter['carriers'][name], locale


def select_dialect(stock, revised):
    require(type(stock) is int and type(revised) is int and
            0 < stock <= MAX_BYTES and 0 < revised <= MAX_BYTES, 'unsupported_script_size')
    if stock == revised and stock < BLOCK:
        return short_stock_delta.ALGORITHM, 'subblock-equal'
    modes = (
        (short_resize_stock_delta, 'subblock-resize'),
        (midblock_window, 'midblock-growth'),
        (midblock_shrink, 'midblock-shrink'),
    )
    for codec, mode in modes:
        if codec.valid_sizes(stock, revised):
            return codec.ALGORITHM, mode
    if stock >= BLOCK and revised >= BLOCK:
        tail = BLOCK + revised % BLOCK
        if tail <= stock:
            return delta.ALGORITHM, 'shifted-blocks'
        pieces = revised // BLOCK
        widest = (revised + pieces - 1) // pieces
        if widest <= min(delta.CHUNK, stock):
            return delta.ALGORITHM, 'balanced-blocks'
    raise PatchError('unsupported_script_size')


def runtime_for(algorithms):
    require(algorithms and set(algorithms) <= set(ALGORITHMS), 'unsupported_script_dialect')
    # All companions carry the earlier decoders. 1.13 requires a real shrink
    # payload, so never select it for a release with no shrink carrier.
    for codec, version in (
        (midblock_shrink, '1.13.0'), (midblock_window, '1.12.0'),
        (short_resize_stock_delta, '1.11.0'),
    ):
        if codec.ALGORITHM in algorithms:
            return version
    return '1.7.0'


def decide(profile, item):
    name, path = item['name'], item['path']
    stock, _ = native_slot(profile, name, path)
    source, target = item['original'], item['output']
    require(source == {'size': stock['size'], 'sha256': stock['sha256']}, 'source_changed')
    require(type(target['sha256']) is str and len(target['sha256']) == 64
            and all(char in '0123456789abcdef' for char in target['sha256']), 'output_changed')
    if source == target:
        return None
    algorithm, shape = select_dialect(stock['size'], target['size'])
    return Decision(name, stock['size'], stock['sha256'], target['size'], target['sha256'], algorithm, shape)


def authenticated_bytes(stream, size, digest, error):
    stream.seek(0)
    raw = stream.read(size + 1)
    require(len(raw) == size and sha256(raw).hexdigest() == digest, error)
    return raw


def verify_native(profile, plan, original, target, formats):
    stock, locale = native_slot(profile, plan.name, plan.name)
    config = stock['config'] | {'language': locale}
    other = config | {'language': 'ja' if locale == 'en' else 'en'}
    codec = formats.get(stock['format'])
    require(codec is not None and codec.version == '1.0.0' and codec.format_id == stock['format'], 'unsupported_script_codec')
    before = authenticated_bytes(original, plan.stock_size, plan.stock_sha256, 'source_changed')
    after = authenticated_bytes(target, plan.target_size, plan.target_sha256, 'output_changed')
    try:
        previous, updated = (codec.parse(raw, config) for raw in (before, after))
        require(len(previous.units) == len(updated.units), 'invalid_outputs')
        edits = {}
        for old, new in zip(previous.units, updated.units, strict=True):
            require(new == replace(old, source=new.source), 'invalid_outputs')
            if old.source != new.source:
                edits[old.key] = new.source
        require(edits and codec.render(previous, edits, config) == after, 'invalid_outputs')
        require(codec.parse(before, other).units == codec.parse(after, other).units, 'invalid_outputs')
    except FormatError as exc:
        raise PatchError('invalid_outputs') from exc
    return before, after


def plan_group(profile, candidates, formats, *, other_algorithms=(), checkpoint=lambda: None):
    """Approve the complete script group before a caller begins writing release wire."""
    decisions, names = [], set()
    for item, original, revised in candidates:
        checkpoint()
        require(item['name'] not in names, 'invalid_outputs')
        names.add(item['name'])
        planned = decide(profile, item)
        if planned is None:
            prior = item['original']
            authenticated_bytes(original, prior['size'], prior['sha256'], 'source_changed')
            authenticated_bytes(revised, prior['size'], prior['sha256'], 'output_changed')
        else:
            verify_native(profile, planned, original, revised, formats)
            decisions.append(planned)
    return runtime_for(tuple(item.algorithm for item in decisions) + tuple(other_algorithms)), tuple(decisions)


def aligned_ends(original, revised):
    common = min(len(original), len(revised))
    lead = next((i for i in range(common) if original[i] != revised[i]), common)
    tail = next((i for i in range(common-lead) if original[-1-i] != revised[-1-i]), common-lead)
    return tuple(row for row in ((0, 0, lead), (len(original)-tail, len(revised)-tail, tail)) if row[2])


def write(profile, approved, item, original, revised, output, formats, check=lambda: None):
    """Recheck immutable bytes and the roster's native contract before writing."""
    planned = decide(profile, item)
    require(planned is not None and planned == approved, 'invalid_outputs')
    before, after = verify_native(profile, planned, original, revised, formats)
    for codec in SHORT_DIALECTS:
        if planned.algorithm == codec.ALGORITHM:
            wire = codec.encode(before, after)
            check()
            require(output.write(wire) == len(wire), 'invalid_outputs')
            return {'literal_bytes': 0, 'original_sha256': planned.stock_sha256, 'output_sha256': planned.target_sha256}
    if planned.block_shape == 'balanced-blocks':
        # This existing writer emits the ordinary v2 grammar. Its numeric
        # admission is repeated in select_dialect before native verification.
        from scriptneko.game_patches.norco_full_stock_delta import balanced

        return balanced(BytesIO(before), BytesIO(after), output, len(before), len(after), check)
    return delta_shifted_xor.encode(BytesIO(before), BytesIO(after), output, len(before), len(after),
                                    aligned_ends(before, after), checkpoint=check)
