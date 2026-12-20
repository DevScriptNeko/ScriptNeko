# SPDX-License-Identifier: GPL-3.0-only
"""Validate direct EPHEMERAL HESL/HPAC edits before stock-dependent v2 transport."""

from hashlib import sha256
from io import BytesIO

from plugins.vn_hunex_pc.compact_package import CompactHuneX, relocated_record
from plugins.vn_hunex_pc.complete_package import Binding, body, table
from plugins.vn_hunex_pc.dialogue_packed import HesePackedSpeakerDialogue
from plugins.vn_hunex_pc.hesl import HeslArchive, VARIANT as HESL, directory
from plugins.vn_hunex_pc.hpb import COMMON, MAX_COMMON
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError


PROFILES = {
    'profile_ephemeral_packed_speakers:windows-886730-en-v1': (
        'eng', 9_411_680, '902572e2f496b5f4d2e4cddfac0828d3f08e65442366816408346412f44b27b4'),
    'profile_ephemeral_packed_speakers:windows-886730-es-v2': (
        'spa', 9_372_480, '5ae4675d678253291f04f03f45fc0c8c17e8041d81578a2601eacae29e79fb08'),
    'profile_ephemeral_packed_speakers:windows-886730-ja-v2': (
        'jpn', 8_614_528, '4c301d7f78a342af3ec332e9f0d468bd00eb22dbad2e34a404ecd310b5c8ec0c'),
}
STOCK = {
    COMMON: (5_654_336, 'fc5bf9baa6e75c65594d6aff725bcb6a1354b9314d11e0c256c7533f52044973'),
    'data/adv.hpb': (1_554_743_744, '72dff46007ffaabcd5d87e7d74b5844e14ad9aae67760896b3616937eb9246a2'),
    'data/data.hpb': (408_928_704, '26d3eeb8e0070728b8190ef783536e24267feb723ba50fbd26fa98415e349c28'),
    'ephemeral.exe': (4_483_440, '0907fdff52c44950ea2a2ffeb993cb12a3a0f172e35aa39109974e333ee9c38d'),
}
STORY = {'variant': 'hese-pc-glyph-branches-v1'}
MAX_SCRIPT = 64 * 1024**2


def stock_scope(profile):
    route = PROFILES.get(profile.get('profile_id')) if profile.get('version') == '2.1.0' else None
    if route is None:
        return None
    suffix, size, digest = route
    name = f'data/script_{suffix}.heslnk'
    return suffix, name, STOCK | {name: (size, digest)}


def select(profile, plan, outputs):
    scope = stock_scope(profile)
    if scope is None:
        return None
    _, script, stock = scope
    files = plan['files']
    require(len(files) == len(stock) and set(outputs) == set(stock)
            and all(row['name'] == row['path'] for row in files), 'invalid_outputs')
    require({row['name']: (row['size'], row['sha256']) for row in files} == stock, 'source_changed')
    changed = {name for name, row in outputs.items() if (row['size'], row['sha256']) != stock[name]}
    return scope if changed and changed <= {COMMON, script} else None


def story(stock, target, checkpoint):
    before, charset = directory(stock)
    after, revised_charset = directory(target)
    require(charset == revised_charset and [row.name for row in before] == [row.name for row in after],
            'output_changed')
    source, result = BytesIO(stock), BytesIO()
    archive = HeslArchive()
    config = {'variant': HESL}
    index = archive.inspect(source, config)
    codec = HesePackedSpeakerDialogue()
    changes = []
    for member, old, updated in zip(index.members, before, after, strict=True):
        checkpoint()
        original = stock[old.start:old.start + old.size]
        raw = target[updated.start:updated.start + updated.size]
        if original == raw:
            require(old == updated, 'output_changed')
            continue
        require(old.name != 'charset' and updated.start >= len(stock), 'output_changed')
        base = codec.parse(charset + original, STORY)
        revised = codec.parse(charset + raw, STORY)
        require([(row.key, row.speaker) for row in base.units] == [(row.key, row.speaker) for row in revised.units],
                'output_changed')
        edits = {a.key: b.source for a, b in zip(base.units, revised.units, strict=True) if a.source != b.source}
        require(edits and codec.render(base, edits, STORY) == charset + raw, 'output_changed')
        changes.append((updated.start, member.key, BytesIO(charset + raw)))
    require(changes, 'output_changed')
    archive.rebuild(source, index, {key: raw for _, key, raw in sorted(changes)}, result, config)
    require(result.getvalue() == target, 'output_changed')


def common(stock, target, suffix, charset, checkpoint):
    before, after = table(stock, len(stock), True), table(target, len(target), True)
    require([row.name for row in before] == [row.name for row in after], 'output_changed')
    editable = {'dialog': ('image', 'images/dialog.hgtc'),
                f'dialog_common_{suffix}': ('ui', f'ui/dialog_common_{suffix}.hese')}
    changes = []
    for old, updated in zip(before, after, strict=True):
        checkpoint()
        original, revised = body(BytesIO(stock), old), body(BytesIO(target), updated)
        if original == revised:
            require(old == updated, 'output_changed')
            continue
        require(old.name in editable and old.expanded == updated.expanded == 0, 'output_changed')
        kind, name = editable[old.name]
        prefix = charset if kind == 'ui' else b''
        binding = Binding(kind, None, (old,), name, len(original) + len(prefix))
        CompactHuneX().canonical(binding, prefix + original, prefix + revised)
        changes.append((old, updated, revised))
    require(changes, 'output_changed')
    reconstructed = bytearray(stock)
    for old, updated, raw in sorted(changes, key=lambda change: change[1].offset):
        if len(raw) == old.stored:
            offset = old.offset
            reconstructed[offset:offset + len(raw)] = raw
        else:
            offset = (len(reconstructed) + 63) & ~63
            reconstructed.extend(bytes(offset - len(reconstructed)))
            reconstructed.extend(raw)
        require(offset == updated.offset, 'output_changed')
        relocated_record(reconstructed, old, offset, raw)
    require(reconstructed == target, 'output_changed')


def stock_bytes(stream, size, digest):
    raw = exact(stream, 0, size)
    require(sha256(raw).hexdigest() == digest, 'source_changed')
    return raw


def equal_spans(before, after, checkpoint):
    spans = []
    for offset in range(0, min(len(before), len(after)) - BLOCK + 1, BLOCK):
        checkpoint()
        stop = offset + BLOCK
        if before[offset:stop] != after[offset:stop]:
            continue
        if spans and spans[-1][0] + spans[-1][2] == offset:
            start, _, size = spans[-1]
            spans[-1] = start, start, size + BLOCK
        else:
            spans.append((offset, offset, BLOCK))
    return spans


def write(scope, item, original, target, destination, checkpoint, *, original_script=None):
    suffix, script, stock = scope
    path = item['name']
    require(path == item['path'] and path in {COMMON, script}, 'invalid_outputs')
    size, digest = stock[path]
    require(item['original'] == {'size': size, 'sha256': digest}, 'source_changed')
    limit = MAX_COMMON if path == COMMON else MAX_SCRIPT
    target_size = item['output']['size']
    target_hash = item['output']['sha256']
    require(BLOCK <= target_size <= limit, 'invalid_outputs')
    before, after = stock_bytes(original, size, digest), exact(target, 0, target_size)
    require(sha256(after).hexdigest() == target_hash and before != after, 'output_changed')
    try:
        if path == script:
            story(before, after, checkpoint)
        else:
            require(original_script is not None, 'invalid_outputs')
            _, charset = directory(stock_bytes(original_script, *stock[script]))
            common(before, after, suffix, charset, checkpoint)
    except (FormatError, GameAssetError) as error:
        raise PatchError('output_changed') from error
    spans = equal_spans(before, after, checkpoint)
    facts = encode(original, target, destination, size, target_size, spans, checkpoint)
    require(not facts['literal_bytes'] and facts['original_sha256'] == digest
            and facts['output_sha256'] == target_hash, 'output_changed')
    return facts
