# SPDX-License-Identifier: GPL-3.0-only
"""Private release adapter for the exact No Sleep English-to-Polish font project."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import delta, delta_shifted_xor, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import NativePackageContext

from . import nosleep_font_project_catalog as graph
from . import nosleep_font_project_112_release_scope as expanded


IDENTITY = 'profile_nosleep_native_assets:en-native-polish-font-catalogue-v11', '1.11.0'
COPY_FIELD = 'nosleep_font_project_stock_ranges'
BLOCK_CARRIERS = {graph.FONT, graph.BUILTIN, graph.CATALOG}


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == IDENTITY or expanded.matches(profile)


def evidence(data):
    return {'size': len(data), 'sha256': sha256(data).hexdigest()}


def admit(plan, outputs, profile, locale, extras):
    """Reject unsupported release requests using frozen project metadata only."""
    selected = matches(profile)
    languages = profile.get('source_locales')
    if selected:
        graph.require(languages in (['en'], ('en',)), 'invalid', 'The project source locale must be English')
        graph.require(len(plan['files']) == 287, 'source_changed', 'The complete scoped No Sleep source plan is required')
        if expanded.matches(profile):
            expanded.validate(plan, outputs, graph, lambda *args: algorithm(*args, profile=profile))
        else:
            graph.project_scope(plan, outputs)
    return graph.donor_rows(extras, selected_profile=selected, source_language='en' if selected else None,
                            target_language=locale)


def load(path, size, digest, checkpoint):
    checkpoint()
    with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as source:
        data = source.read(size + 1)
    graph.require(evidence(data) == {'size': size, 'sha256': digest}, 'source_changed',
                  'A frozen No Sleep release input changed before font preparation')
    return data


def unchanged_slices(length, written):
    cursor, slices = 0, []
    for low, high in written:
        if cursor < low:
            slices.append((cursor, cursor, low - cursor))
        cursor = high
    if cursor < length:
        slices.append((cursor, cursor, length - cursor))
    return slices


def read_results(originals, exported, checkpoint):
    from plugins.vn_unity_container.nosleep_builtin import NoSleepBuiltinPackage, VARIANT

    capture = (graph.FONT, graph.BUILTIN, graph.CATALOG, graph.HASH, graph.SETTINGS)
    stock = {name: load(originals[name], *graph.CAPTURE[name], checkpoint) for name in capture}
    destinations = (graph.BUILTIN, graph.CATALOG, graph.HASH, graph.SETTINGS)
    output = {name: load(exported[name]['path'], exported[name]['size'], exported[name]['sha256'], checkpoint)
              for name in destinations}
    config = {'variant': VARIANT, 'bundle_file': graph.BUILTIN}
    context = NativePackageContext(*graph.EDITIONS)

    def verify(bundles):
        NoSleepBuiltinPackage().inspect({name: BytesIO(bundles[name]) for name in destinations}, config, context=context)

    verify(stock)
    verify(output)
    return stock, output, verify


@contextmanager
def prepare(room, *, profile, plan, outputs, originals, locale, extras, checkpoint):
    from . import nosleep_tmp_native

    graph.require(matches(profile), 'invalid', 'Select the exact No Sleep font profile')
    selected, pending = admit(plan, outputs, profile, locale, extras)
    assert not pending
    by_name = {row['name']: row for row in outputs}
    donor, notice = (load(Path(selected[name]['source']), selected[name]['size'], selected[name]['sha256'], checkpoint)
                     for name in (graph.FONT_DONOR, graph.FONT_NOTICE))
    stock, exported, validate = read_results(originals, by_name, checkpoint)
    font, catalog, fingerprint, _, spans, _ = nosleep_tmp_native.build(
        *(stock[name] for name in (graph.FONT, graph.CATALOG, graph.HASH, graph.SETTINGS)), donor, notice)
    checkpoint()
    merged, merged_hash = graph.composition(stock[graph.CATALOG], stock[graph.HASH],
                                           exported[graph.CATALOG], exported[graph.HASH], catalog, fingerprint,
                                           builtin_bytes=len(exported[graph.BUILTIN]), font_bytes=len(font))
    validate({**exported, graph.CATALOG: merged, graph.HASH: merged_hash})
    changed = {graph.FONT: font, graph.CATALOG: merged, graph.HASH: merged_hash}
    ranges = {graph.FONT: spans,
              graph.CATALOG: unchanged_slices(len(merged), ((graph.BUILTIN_OFFSET, graph.BUILTIN_OFFSET + 8),
                                                           (graph.FONT_OFFSET, graph.FONT_OFFSET + 4)))}
    if stock[graph.BUILTIN] != exported[graph.BUILTIN]:
        prefix = next((index for index, pair in enumerate(zip(stock[graph.BUILTIN], exported[graph.BUILTIN]))
                       if pair[0] != pair[1]), min(len(stock[graph.BUILTIN]), len(exported[graph.BUILTIN])))
        graph.require(prefix > 0, 'conflict', 'The built-in bundle no longer has its native prefix')
        by_name[graph.BUILTIN] = dict(by_name[graph.BUILTIN], **{COPY_FIELD: [(0, 0, prefix)]})
    with TemporaryDirectory(prefix='sn-nosleep-local-font-output-', dir=room) as temporary:
        for index, (name, raw) in enumerate(changed.items()):
            path = Path(temporary) / f'{index}.bin'
            path.write_bytes(raw)
            by_name[name] = dict(by_name[name], **evidence(raw), path=path)
            if name in ranges:
                by_name[name][COPY_FIELD] = ranges[name]
            checkpoint()
        yield list(by_name.values()), notice


def algorithm(name, path, original, output, *, profile=None):
    if profile is not None and expanded.matches(profile) and name in expanded.STOCK_TEXT:
        return expanded.choose(name, path, original, output)
    if original == output:
        return delta.ALGORITHM
    if path != name or name not in graph.CAPTURE or (original['size'], original['sha256']) != graph.CAPTURE[name]:
        raise PatchError('invalid_outputs')
    if name in BLOCK_CARRIERS and delta.BLOCK <= output['size'] <= 75 * 1024**2:
        return delta.ALGORITHM
    if name in (graph.HASH, graph.TEXT) and 0 < original['size'] == output['size'] < 64 * 1024:
        return short_stock_delta.ALGORITHM
    if name == graph.TEXT and short_resize_stock_delta.valid_sizes(original['size'], output['size']):
        return short_resize_stock_delta.ALGORITHM
    raise PatchError('invalid_outputs')


def encode(item, original, target, sink, ranges, checkpoint, *, profile=None):
    before, after = item['original'], item['output']
    chosen = algorithm(item['name'], item['path'], before, after, profile=profile)
    if chosen != item['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    if chosen == delta.ALGORITHM:
        return delta_shifted_xor.encode(original, target, sink, before['size'], after['size'], ranges, checkpoint)
    if ranges:
        raise PatchError('invalid_outputs')
    old, new = original.read(before['size'] + 1), target.read(after['size'] + 1)
    if evidence(old) != before or evidence(new) != after:
        raise PatchError('source_changed')
    codec = short_stock_delta if chosen == short_stock_delta.ALGORITHM else short_resize_stock_delta
    sink.write(codec.encode(old, new))
    checkpoint()
    return {'original_sha256': before['sha256'], 'output_sha256': after['sha256']}
