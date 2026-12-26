# SPDX-License-Identifier: GPL-3.0-only
"""Experimentally replace reviewed AJPM-A frames in an unsigned copy of Marco data.xp3.

Use xp3_marco_ajpm.py to get the input images. Supply a separate edit directory
with names such as 328-00-color.png or 329-02-plane.png. Edited color blocks
use lossy JPEG quantization. The byte plane is independent and lossless.
No game-side playback, composition or acceptance of the output is assumed.
"""
import argparse
import os
import re
import sys
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

import xp3_marco_ajpm as io_tools
from plugins.vn_kirikiri import locale_xp3, marco_ajpm
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_library import paths
from scriptneko.sdk import GameAssetError, Invocation
from scriptneko.sdk._scope import invocation_scope


def _check(ok):
    if not ok:
        raise ValueError('Expected reviewed stock, separate folders and valid frame changes')


def _open(folder, name):
    return paths.open_readonly(folder, name, prevent_changes=True, writable_parents=True)


def _edits(folder):
    selected = {}
    limit = sum(s.count * 2 for s in marco_ajpm.STOCK.values())
    for n, (name, _) in enumerate(paths.directory_entries(folder)):
        _check(n < limit)
        m = re.fullmatch(r'([1-9][0-9]{0,2})-([0-9]{2})-(color|plane)\.png', name)
        _check(m)
        member, frame = int(m[1]), int(m[2])
        _check(member in marco_ajpm.STOCK and frame < marco_ajpm.STOCK[member].count)
        with _open(folder, name) as f:
            ident = paths.file_identity(f)
            _check(24 <= ident['size'] <= 16 * 1024**2)
            buf = f.read(ident['size'] + 1)
            _check(ident == paths.file_identity(f) and len(buf) == ident['size'])
            digest = sha256(buf).hexdigest()
        selected.setdefault(member, {}).setdefault(frame, {})[m[3]] = name, ident, digest
    _check(selected)
    return selected


def _png(folder, entry):
    if entry is None:
        return None
    name, ident, digest = entry
    with _open(folder, name) as f:
        _check(paths.file_identity(f) == ident)
        raw = f.read(ident['size'] + 1)
        _check(len(raw) == ident['size'] and sha256(raw).hexdigest() == digest and paths.file_identity(f) == ident)
    return raw


def _body(codec, f, record):
    _check(0 < record.original <= 32 * 1024**2)
    return b''.join(codec._decoded_blocks(f, record))


def _build(codec, f, idx, folder, selection):
    output, changes = {}, {}
    for member, frames in sorted(selection.items()):
        key = f'member-{member:06d}'
        rec = idx.member(key).state
        _check(rec.name.lower().endswith('.amv'))
        raw = _body(codec, f, rec)

        def load(n, items=frames):
            return tuple(_png(folder, items[n].get(k)) for k in ('color', 'plane'))

        changed = marco_ajpm.rebuild_stream(raw, member, tuple(frames), load)
        if changed != raw:
            changes[key] = marco_ajpm.verify_edit(raw, changed)
            _check(changes[key] and set(changes[key]) <= set(frames))
            output[key] = BytesIO(changed)
    return output, changes


def _previous(stack, exported, codec, idx, buffers):
    cfg = {'variant': locale_xp3._MARCO_UI.variant}
    slot = locale_xp3._MARCO_FRAMES
    names = [name.casefold() for name, _ in paths.directory_entries(exported)]
    _check(names.count(slot.path) == 1 and not any(n.endswith('.sig') for n in names))
    f = stack.enter_context(_open(exported, slot.path))
    ident = paths.file_identity(f)
    _check(slot.size <= ident['size'] <= slot.size + 256 * 1024**2)
    previous = codec.inspect(f, cfg)
    total = 0
    for m in previous.members:
        old = idx.member(m.key)
        _check(old.name == m.name and old.key not in buffers)
        if m.state.raw != old.state.raw:
            total += m.size
            _check(total <= 192 * 1024**2)
            buffers[m.key] = BytesIO(_body(codec, f, m.state))
    _check(paths.file_identity(f) == ident)
    return ident


def _verify(out, slot, before, cfg, buffers):
    with _open(out, slot.path) as f:
        ident = paths.file_identity(f)
        codec = XP3ArchiveCodec()
        after = codec.inspect(f, cfg)
        changed = 0
        for a, b in zip(before.state.records, after.state.records, strict=True):
            _check(a.name == b.name)
            changed += int(a.raw != b.raw)
        _check(changed == len(buffers))
        for key in buffers:
            _check(_body(codec, f, after.member(key).state) == buffers[key].getvalue())
        f.seek(0)
        digest = sha256()
        while block := f.read(1024**2):
            digest.update(block)
        _check(buffers or digest.hexdigest() == slot.digest)
        _check(paths.file_identity(f) == ident)
        return {'changed_members': changed, 'bytes': ident['size'], 'sha256': digest.hexdigest()}


def run(game, destination, edits, exported=None):
    game = paths.validated_local_root(game)
    edits = io_tools._outside(game, edits)
    base = io_tools._outside(edits, io_tools._outside(game, destination))
    if exported is not None:
        exported = io_tools._outside(game, exported)
        io_tools._outside(exported, base)
    slot = locale_xp3._MARCO_FRAMES
    cfg = {'variant': slot.variant}
    codec = XP3ArchiveCodec()
    with invocation_scope(Invocation(surface='game_asset', readonly=True)), ExitStack() as stack:
        src = stack.enter_context(_open(game, slot.path))
        ident = paths.file_identity(src)
        _check(ident['size'] == slot.size)
        index = codec.inspect(src, cfg)
        files = _edits(edits)
        buffers, changed = _build(codec, src, index, edits, files)
        if exported is not None:
            prior = _previous(stack, exported, codec, index, buffers)
        with io_tools._new_folder(game, base) as (out, create):
            with create(slot.path) as target:
                codec.rebuild(src, index, buffers, target, cfg)
                target.flush()
                os.fsync(target.fileno())
            report = _verify(out, slot, index, cfg, buffers)
            _check(ident == paths.file_identity(src))
            paths.assert_unchanged(game, slot.path, ident)
            _check(files == _edits(edits))
            if exported is not None:
                paths.assert_unchanged(exported, slot.path, prior)
            report.update(original=slot.digest, changed_frames=changed, preserved_edits=len(buffers)-len(changed))
            return out, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Original installation')
    parser.add_argument('destination', type=Path, help='Existing work folder outside all inputs')
    parser.add_argument('edits', type=Path, help='Separate folder of numbered color or plane PNGs')
    parser.add_argument('--exported', type=Path, help='Optional ordinary unsigned ScriptNeko data.xp3 export folder')
    args = parser.parse_args()
    try:
        folder, report = run(**vars(args))
    except (OSError, ValueError, GameAssetError):
        parser.error('Failed to validate or export. Discard any partial output.')
    print('Experimental unsigned copy. Composition and runtime support are unverified.')
    print(repr(str(folder)), report)


if __name__ == '__main__':
    main()
