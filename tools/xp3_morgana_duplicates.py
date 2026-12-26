# SPDX-License-Identifier: GPL-3.0-only
"""Review matching Chinese and shared images with unresolved use in two editions.

Export one PNG for each identical pair. To change one or more pairs, supply
a folder of those PNGs and a separate, complete two-file project export.
Both copies are changed. This may affect every language. No load order is
assumed. The output is for local review only. Never install it automatically.
"""
import argparse
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import secrets
import sys
import tempfile

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import locale_xp3, seven_days_jpeg
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_library.paths import file_identity, open_readonly, validated_local_root
from scriptneko.sdk import GameAssetError, Invocation, decode_png_rgba, encode_rgba_png, parse_png_chunks
from scriptneko.sdk._scope import invocation_scope
from tools.prepare_kag_archive import _publish_stage
from tools.xp3_morgana_png import preserve_png


# Exact member path hashes in the two pinned installation files. No wildcard
# matching, case folding, heuristic priority or extracted game paths on disk.
_PAIRS = {
    'morgana': frozenset({
        '52f32e2876b194c49b0c5b50c503bd646bad094bd2c469c4622e4a77493ec512',
        '206ecf3a6806ec9dec7703d067c66e89ee8b87cb5d6d1678bca27aa9d267b89d',
        '3500a1292fd63f3e2cdc10708f09cec4158baa23ddfa8b64da95d804b0118391',
        'a4a0bd8f1bbaba53ad9ffaaae377502c59c1ca20860ac182a54d84ba6cf23ded',
        'd7e7113921e44f36226f3019727ce80e992ff8f8b9e82016573cd08be3cf371a',
        'a54a6e056328be94959a220e07326f47b412967d25d6c675338c3fb3d5b35417',
    }),
    'requiem': frozenset({
        '5565c3b6622e7d423a7a0f39dccba40eb136b96d1caa92548ee6c2de7d5898b1',
        '58bbb5369607f6332c2cba699b255e0c14b460599b00f4a1543d804a36cf1dc8',
        'b5cfe9bbf0c87f4fc2a2b61cd087e75a52f7f82ab6a9e018aae796d9e37f2fab',
        '3ac7200ba9fd0f16ba9f546aea5cf2b7858c48173503de70704ba68e3e05416c',
        'a702cbd2ffa88e38d01a7c56a01c8e3b71776343f4f45a8a9d6f6a5be0c5086e',
        'aa8d9fe943341f036d0515365a371be1608a544b425470a034470b7ac30a8cc5',
        'f5cb09ec3476d936959417d8bc338ae203aa5a1c06c6d98df3b50b3684535377',
        'b2c0e58a00627ddd5ac5ef8e91cacb39ca1a589e4190b50d1a60db30f6526b8a',
        '252755b308da379b02877ac9aa374f110108186ebd26b0ae656db0f956ce7ff3',
        'e1da30ba4813b8579fc3025627c76955d3249172d8af7ddfb8fa1c44246e8c6f',
        '2ce3b4e87cedf9bc5b92d71974fd25ed47a4e1a366d76ba619613c71311559d2',
        'a3a2342f6402678192dec074220c287ec504a17982f05bad7cd790a4a0f63a57',
        '346387a0cc1b5e2a410d98cff9dd9715e14381eb8ff5a234f0e2b291ed2e9dbe',
        'df348ccf1edeac18e3156eb9caa9298bc9b31b2ff7a395bdc2740f6c61d528dd',
        'bd4e52053426bf6defb015298b1f3c8842bf3fc372f61b7138c01e5874bd3a4d',
        '70529f37f3d789897a1a9e27ca0e9ede9eaae72418ccfe50683a9b05b8c33022',
        'b41e4058ed08d3f4b3be0c0c96df888fb71552df41494fe3fc5e185930580b3f',
        '0ee7e3e687e2c8119807c352093c1464342ebfca1100f58d8b5acf2b72b495c7',
        '99c64d20707cb1ce4e1d606620a30af3ec5f904ca444a9a5d6ab16cb248d211a',
        '1f707200cd89c65d574c19a2514eab721c9bdf72ec172850e1ba3ded1d2091e0',
    }),
}
_MAX = 128 * 1024**2


def _check(ok):
    if not ok:
        raise ValueError('Expected the original archive pair and a compatible project export')


def _digest(stream):
    stream.seek(0)
    value = sha256()
    for block in iter(lambda: stream.read(1024**2), b''):
        value.update(block)
    stream.seek(0)
    return value.hexdigest()


def _read(stream, index, cfg, keys):
    members = {m.key: m for m in index.members}
    _check(set(keys) <= members.keys() and sum(members[k].size for k in keys) <= _MAX)
    values = {}

    @contextmanager
    def output(key):
        with BytesIO() as data:
            yield data
            values[key] = data.getvalue()

    if keys:
        XP3ArchiveCodec().read_members(stream, index, tuple(keys), output, cfg)
    _check(set(values) == set(keys))
    return values


def _find(title, index):
    items = {}
    for m in index.members:
        identifier = sha256(m.name.encode()).hexdigest()
        if identifier in _PAIRS[title]:
            _check(identifier not in items and m.size <= 1024**2)
            items[identifier] = m
    _check(items.keys() == _PAIRS[title])
    return items


def _image(name, original, edit):
    jpg = name.casefold().endswith('.jpg')
    _check(jpg or name.casefold().endswith('.png'))
    if jpg:
        codec = seven_days_jpeg.SevenDaysJpeg()
        cfg = codec.stock_config(original)
        doc = codec.decode(original, cfg)
        frame, = doc.frames
        preview = frame.png
    else:
        preview = encode_rgba_png(*decode_png_rgba(original))
    if edit is None:
        return preview, original
    w, h, _, _, trailer = parse_png_chunks(edit)
    _check(0 < w <= 800 and 0 < h <= 600 and not trailer)
    wanted = decode_png_rgba(edit)
    before = decode_png_rgba(preview)
    _check(wanted[:2] == before[:2])
    if wanted == before:
        return preview, original
    if not jpg:
        return preview, preserve_png(original, edit)
    raw = codec.encode(doc, {frame.frame_id: edit}, cfg)
    fresh, = codec.decode(raw, cfg).frames
    _check(seven_days_jpeg.layout(raw) == seven_days_jpeg.layout(original))
    _check(decode_png_rgba(fresh.png) != before)
    return preview, raw


def _build(stream, index, cfg, edits, output):
    XP3ArchiveCodec().rebuild(stream, index, {k: BytesIO(v) for k, v in edits.items()}, output, cfg)


def _delta(original, project):
    _check([(m.name, m.key) for m in original.members] == [(m.name, m.key) for m in project.members])
    return {a.key for a, b in zip(original.members, project.members, strict=True) if a.state.raw != b.state.raw}


def _prior(stream, original, cfg, source, blocked):
    # The native reader verifies stock prefix, directory, allowed edits and
    # every changed member. Also require exact replay from original inputs.
    current = XP3ArchiveCodec().inspect(source, cfg)
    keys = _delta(original, current)
    _check(not keys.intersection(blocked))
    edits = _read(source, current, cfg, keys)
    with BytesIO() as trial:
        _build(stream, original, cfg, edits, trial)
        _check(_digest(trial) == _digest(source))
    return edits


def _save(output, stream, index, slot, cfg, edits):
    with (output / slot.path).open('xb') as f:
        _build(stream, index, cfg, edits, f)
    with open_readonly(output, slot.path) as f:
        fresh = XP3ArchiveCodec().inspect(f, cfg)
        _check(_delta(index, fresh) == edits.keys())
        _check(_read(f, fresh, cfg, edits) == edits)
        result = _digest(f)
        _check((result == slot.digest) == (not edits))
        return result


def _inputs(folder, names):
    files = {f.name for f in folder.iterdir()}
    _check(files and files <= names)
    values = {}
    for name in sorted(files):
        with open_readonly(folder, name, prevent_changes=True, writable_parents=True) as f:
            start = file_identity(f)
            _check(0 < start['size'] <= 4 * 1024**2)
            value = f.read(start['size'] + 1)
            _check(len(value) == start['size'] and file_identity(f) == start)
            values[name] = value
    return values


def _separate(*folders):
    for a in range(len(folders)):
        for b in range(a):
            first, second = folders[a], folders[b]
            _check(not any(first.samefile(v) for v in (second, *second.parents)))
            _check(not any(second.samefile(v) for v in first.parents))


def run(title, game, destination, *, project=None, edits=None, confirm_shared=False):
    _check(title in _PAIRS and ((edits is None and project is None and not confirm_shared)
           or (edits is not None and project is not None and confirm_shared is True)))
    game, destination = map(validated_local_root, (game, destination))
    if edits is not None:
        project, edits = map(validated_local_root, (project, edits))
        _separate(game, destination, project, edits)
    else:
        _separate(game, destination)
    slots = [locale_xp3.VARIANTS[f'plain-{title}-{s}-v1'] for s in ('base', 'zh-CN-ui')]
    identifiers = {k: f'{title}-{k}.png' for k in _PAIRS[title]}
    requested = _inputs(edits, set(identifiers.values())) if edits is not None else {}
    records, pairs, selected, report = [], {}, {}, {}
    final = destination / (title + '-review-' + secrets.token_hex(10))
    with invocation_scope(Invocation(surface='game_asset', readonly=True)), ExitStack() as stack:
        def opened(folder, slot, extra):
            f = stack.enter_context(open_readonly(folder, slot.path, prevent_changes=True, writable_parents=True))
            before = file_identity(f)
            _check(slot.size <= before['size'] <= slot.size + extra)
            digest = _digest(f)
            if extra == 0:
                _check(digest == slot.digest)
            records.append((f, before, digest))
            return f

        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=destination, prefix='.sn-review-')))
        output = work / 'checked'
        output.mkdir(mode=0o700)
        for side, slot in enumerate(slots):
            stream = opened(game, slot, 0)
            cfg = {'variant': slot.variant}
            index = XP3ArchiveCodec().inspect(stream, cfg)
            members = _find(title, index)
            blocked = {m.key for m in members.values()}
            bodies = _read(stream, index, cfg, blocked)
            prior = {}
            if project is not None:
                source = opened(project, slot, _MAX)
                prior = _prior(stream, index, cfg, source, blocked)
            count = len(prior)
            for key, name in sorted(identifiers.items()):
                member = members[key]
                original = bodies[member.key]
                if not side:
                    pairs[key] = member.name, original
                    preview, changed = _image(member.name, original, requested.get(name))
                    if project is None:
                        with (output / name).open('xb') as f:
                            _check(f.write(preview) == len(preview))
                        with open_readonly(output, name) as f:
                            _check(f.read(len(preview) + 1) == preview)
                    if changed != original:
                        selected[key] = changed
                else:
                    _check(pairs[key] == (member.name, original))
                if key in selected:
                    prior[member.key] = selected[key]
            if project is not None:
                _check(sum(len(v) for v in prior.values()) <= _MAX)
                digest = _save(output, stream, index, slot, cfg, prior)
                report[slot.path] = dict(prior_members=count, changed_pairs=len(selected), sha256=digest)
        for f, before, digest in records:
            _check(file_identity(f) == before and _digest(f) == digest)
        _publish_stage(output, final)
    return final, dict(pairs=len(pairs), modified=len(selected), archives=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('title', choices=sorted(_PAIRS))
    parser.add_argument('game', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--project', type=Path, help='Separate export containing data.xp3 and data_zh.xp3')
    parser.add_argument('--edits', type=Path, help='Folder of approved preview PNGs only')
    parser.add_argument('--confirm-shared', action='store_true', help='Change both copies, including the shared base')
    try:
        path, report = run(**vars(parser.parse_args()))
    except (OSError, ValueError, GameAssetError):
        parser.error('Review failed. Use separate folders, the original game and a fresh zh-CN export.')
    print('Local review only. These shared files may affect all languages. In-game use is unconfirmed.')
    print(path, report)


if __name__ == '__main__':
    main()
