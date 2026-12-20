# SPDX-License-Identifier: GPL-3.0-only
"""Reconstruct all edited EPHEMERAL native carriers before emitting stock deltas."""

from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import SpooledTemporaryFile

from plugins.vn_hunex_pc.compact_package import CompactHuneX, VARIANT as COMPACT
from plugins.vn_hunex_pc.complete_package import body, table
from plugins.vn_hunex_pc.hesl import directory
from plugins.vn_hunex_pc.hpb import COMMON, MAX_COMMON, VOLUMES
from scriptneko.game_library.paths import open_readonly
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext

from .delta import BLOCK
from .delta_shifted_xor import encode, exact
from .ephemeral_gameplay_pair_stock import MAX_SCRIPT, equal_spans, stock_scope, story
from .errors import PatchError
from .reader import require


SOURCE_LOCALE = {'eng': 'en', 'spa': 'es', 'jpn': 'ja'}
CARRIER_LIMITS = {COMMON: MAX_COMMON, **dict.fromkeys(VOLUMES.values(), 2**32-1)}


def selected(profile, plan, outputs):
    scope = stock_scope(profile)
    if scope is None:
        return None
    _, script, stock = scope
    files = plan['files']
    require(len(files) == len(stock) and set(outputs) == set(stock)
            and all(row['name'] == row['path'] for row in files), 'invalid_outputs')
    require({row['name']: (row['size'], row['sha256']) for row in files} == stock, 'source_changed')
    changed = {name for name, row in outputs.items() if (row['size'], row['sha256']) != stock[name]}
    require(changed <= {COMMON, script, *VOLUMES.values()}
            and (not changed.intersection(VOLUMES.values()) or COMMON in changed), 'invalid_outputs')
    return (scope, changed) if changed else None


class DigestSink:
    def __init__(self):
        self.size = 0
        self.digest = sha256()

    def seek(self, offset, whence=0):
        require(offset == 0 and whence == 2, 'output_changed')
        return self.size

    def tell(self):
        return self.size

    def write(self, raw):
        self.digest.update(raw)
        self.size += len(raw)
        return len(raw)

    def evidence(self):
        return {'size': self.size, 'sha256': self.digest.hexdigest()}


def read_bounded(stream, limit):
    size = stream.seek(0, 2)
    require(BLOCK <= size <= limit, 'invalid_outputs')
    return exact(stream, 0, size)


def row_layout(row):
    return row.stored, row.expanded, row.crc, row.expanded_crc


def volume_index(common, group, size):
    outer, = (row for row in table(common, len(common), True) if row.name == group)
    require(outer.expanded == 0, 'output_changed')
    return table(body(BytesIO(common), outer), size, False)


def volume_spans(original, target, original_root, target_root, group, checkpoint):
    before = volume_index(original_root, group, original.seek(0, 2))
    after = volume_index(target_root, group, target.seek(0, 2))
    require([row.name for row in before] == [row.name for row in after], 'output_changed')
    spans = sorted(((old.offset, updated.offset, old.stored)
                    for old, updated in zip(before, after, strict=True) if row_layout(old) == row_layout(updated)),
                   key=lambda row: row[1])
    merged = []
    for stock, output, size in spans:
        checkpoint()
        if merged:
            previous_stock, previous_output, count = merged[-1]
            gap = stock - previous_stock - count
            same_gap = gap == output - previous_output - count and 0 <= gap <= 1024**2
            if same_gap and exact(original, stock-gap, gap) == exact(target, output-gap, gap):
                merged[-1] = previous_stock, previous_output, count + gap + size
                continue
        merged.append((stock, output, size))
    return merged


def story_captures(stock, changed, checkpoint):
    if stock == changed:
        return {}, []
    story(stock, changed, checkpoint)
    original, charset = directory(stock)
    revised, _ = directory(changed)
    recorded, copies = {}, []
    for old, updated in zip(original, revised, strict=True):
        if old == updated:
            continue
        require(old.name != 'charset' and updated.start >= len(stock), 'output_changed')
        recorded[f'story/{old.name}.hese'] = updated.start, charset + changed[updated.start:updated.start+updated.size]
        shift_spans = []
        for offset in range(0, min(old.size, updated.size) - 4095, 4096):
            checkpoint()
            source, destination = old.start+offset, updated.start+offset
            if stock[source:source+4096] != changed[destination:destination+4096]:
                continue
            if shift_spans and shift_spans[-1][0] + shift_spans[-1][2] == source:
                a, b, count = shift_spans[-1]
                shift_spans[-1] = a, b, count+4096
            else:
                shift_spans.append((source, destination, 4096))
        copies.extend(shift_spans)
    return recorded, sorted(copies, key=lambda span: span[1])


def put_replacement(stack, directory, raw):
    stream = stack.enter_context(SpooledTemporaryFile(max_size=1024**2, mode='w+b', dir=directory))
    require(stream.write(raw) == len(raw), 'output_changed')
    stream.seek(0)
    return stream


def rebuild_expected(stack, directory, originals, targets, script, suffix, locale, stock, expected, checkpoint):
    archive = CompactHuneX()
    config = {'variant': COMPACT, 'script_file': script}
    context = NativePackageContext(SOURCE_LOCALE[suffix], locale)
    initial = archive.inspect(originals, config, context=context)
    future = archive.inspect(targets, config, context=context)
    require({name: (size, digest.hex()) for name, size, digest in initial.state.pins} == {
        name: stock[name] for name in originals
    }, 'source_changed')
    require({name: {'size': size, 'sha256': digest.hex()} for name, size, digest in future.state.pins} == expected,
            'output_changed')
    original_bindings = dict(initial.state.bindings)
    target_bindings = dict(future.state.bindings)
    require([(r.key, r.name) for r in initial.members] == [(r.key, r.name) for r in future.members]
            and set(original_bindings) == set(target_bindings), 'output_changed')

    before_script = read_bounded(originals[script], MAX_SCRIPT)
    after_script = read_bounded(targets[script], MAX_SCRIPT)
    story_candidates, shifted_story = story_captures(before_script, after_script, checkpoint)
    changed = []
    story_count = 0
    for key, before in original_bindings.items():
        checkpoint()
        after = target_bindings[key]
        require((before.kind, before.group, before.name) == (after.kind, after.group, after.name), 'output_changed')
        if before.kind == 'story':
            row = story_candidates.get(before.name)
            if row:
                position, raw = row
                changed.append((position, key, put_replacement(stack, directory, raw)))
                story_count += 1
            continue
        if row_layout(before.rows[-1]) == row_layout(after.rows[-1]):
            continue
        raw = archive.projected(targets, future, after)
        if raw != archive.projected(originals, initial, before):
            changed.append((after.rows[0].offset, key, put_replacement(stack, directory, raw)))
    require(changed and story_count == len(story_candidates), 'output_changed')
    sinks = {name: DigestSink() for name in originals}
    replacements = {key: stream for _, key, stream in sorted(changed)}
    archive.rebuild(originals, initial, replacements, sinks, config, context=context)
    require({name: sink.evidence() for name, sink in sinks.items()} == expected, 'output_changed')

    original_root = read_bounded(originals[COMMON], MAX_COMMON)
    target_root = read_bounded(targets[COMMON], MAX_COMMON)
    spans = {COMMON: equal_spans(original_root, target_root, checkpoint),
             script: equal_spans(before_script, after_script, checkpoint) + shifted_story}
    for group, name in VOLUMES.items():
        spans[name] = volume_spans(originals[name], targets[name], original_root, target_root, group, checkpoint)
    return spans


def prepare(scope, original_paths, output_rows, locale, directory, checkpoint):
    (suffix, script, stock), changed = scope
    carriers = {COMMON, script, *VOLUMES.values()}
    limits = CARRIER_LIMITS | {script: MAX_SCRIPT}
    require(changed <= carriers and all(BLOCK <= output_rows[name]['size'] <= limits[name] for name in carriers),
            'invalid_outputs')
    with ExitStack() as stack:
        def capture(path):
            require(isinstance(path, Path) and path.is_absolute(), 'invalid_outputs')
            return stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True))

        originals = {name: capture(original_paths[name]) for name in sorted(carriers)}
        targets = {name: capture(output_rows[name]['path']) for name in sorted(carriers)}
        try:
            # Inspect and rebuild under the same read leases. The stock digest is
            # independently verified again by the delta encoder during emission.
            expected = {name: {key: output_rows[name][key] for key in ('size', 'sha256')} for name in carriers}
            for name, stream in originals.items():
                require(stream.seek(0, 2) == stock[name][0], 'source_changed')
            spans = rebuild_expected(stack, directory, originals, targets, script, suffix, locale, stock, expected, checkpoint)
        except (FormatError, GameAssetError) as error:
            raise PatchError('output_changed') from error
        # A dense edit need not leave one complete block equal to stock. The
        # existing runtime accepts a small verified anchor to seed XOR transport.
        for name in changed:
            if spans[name]:
                continue
            positions = {byte: index for index, byte in enumerate(exact(originals[name], 0, BLOCK))}
            for offset, byte in enumerate(exact(targets[name], 0, BLOCK)):
                if byte in positions:
                    spans[name] = [(positions[byte], offset, 1)]
                    break
            require(spans[name], 'invalid_outputs')
        return {name: tuple(spans[name]) for name in changed}


def write(scope, spans, item, original, target, destination, checkpoint):
    (_, _, stock), changed = scope
    name = item['name']
    require(name == item['path'] and name in changed and name in spans, 'invalid_outputs')
    size, digest = stock[name]
    require(item['original'] == {'size': size, 'sha256': digest}, 'source_changed')
    facts = encode(original, target, destination, size, item['output']['size'], spans[name], checkpoint)
    require(facts['original_sha256'] == digest and facts['output_sha256'] == item['output']['sha256']
            and facts['literal_bytes'] == 0, 'output_changed')
    return facts
