# SPDX-License-Identifier: GPL-3.0-only
"""Review missing French cells in a stock Marco patch.xp3 on a private terminal."""
import argparse
import os
import secrets
import sys
import unicodedata
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import locale_xp3, marco, marco_fr
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_library import paths
from scriptneko.sdk import FormatError, GameAssetError

_SLOT = next(s for s in locale_xp3.SLOTS if s.title == 'marco' and s.locale == 'patch')
_CFG = {'variant': _SLOT.variant}


def _require(ok):
    if not ok:
        raise ValueError('Expected the original Marco patch and a separate local destination')


def _source(folder):
    names = [name.casefold() for name, _ in paths.directory_entries(folder)]
    _require(names.count('patch.xp3') == 1)
    signed = bool({'patch.xp3.sig', 'patch.sig'}.intersection(names))
    with paths.open_readonly(folder, 'patch.xp3', prevent_changes=True, writable_parents=True) as f:
        ident = paths.file_identity(f)
        _require(ident['size'] == _SLOT.size)
        data = f.read(_SLOT.size + 1)
        _require(ident == paths.file_identity(f) and sha256(data).hexdigest() == _SLOT.digest)
    return data, ident, signed


def _separate(game, destination):
    base = paths.validated_local_root(destination)
    _require(all(not game.samefile(parent) for parent in (base, *base.parents)))
    return base


def _write(base, payload):
    """Only create a new random child and an exclusive file. Never replace or delete."""
    name = 'Marco-FR-' + secrets.token_hex(12)
    out = base / name
    if os.name == 'nt':
        with paths.pinned_directory(base):
            out.mkdir(mode=0o700)
            with paths.pinned_directory(out), (out / 'patch.xp3').open('xb') as f:
                _require(f.write(payload) == len(payload))
                f.flush()
                os.fsync(f.fileno())
    else:
        with paths._pinned_handle(base) as (_, directory):
            os.mkdir(name, mode=0o700, dir_fd=directory)
            child = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=directory)
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open('patch.xp3', flags, 0o600, dir_fd=child), 'wb') as f:
                    _require(f.write(payload) == len(payload))
                    f.flush()
                    os.fsync(f.fileno())
            finally:
                os.close(child)
    return out


def _collect(doc, ask, show):
    approved = {}
    for unit, (name, count) in zip(doc.units, doc.state.witnesses, strict=True):
        show(f'[{doc.state.source}] {unit.speaker or "—"}  {unit.source}')
        show(f'[fr] {name or "—"}  ({count} matching rows)')
        while True:
            value = ask('French text (Enter skips this row): ')
            if value == '':
                break
            if (not marco._safe(value) or any(unicodedata.category(c) in ('Cf', 'Cs') for c in value)):
                show('Use plain text without markup or hidden controls.')
                continue
            show(f'[fr] {name or "—"}  {value}')
            decision = ask('Type YES to approve, EDIT to retry, or Enter to skip: ')
            if decision == 'YES':
                approved[unit.key] = value
            if decision != 'EDIT':
                break
    return approved


def _review(source, codec, index, language, ask, show):
    changes, found, count = {}, set(), 0
    for member in index.members:
        if not member.name.endswith('.scn'):
            continue
        buf = BytesIO()
        codec.read_member(source, index, member.key, buf, _CFG)
        raw = buf.getvalue()
        digest = sha256(raw).hexdigest()
        if digest not in marco_fr._STOCK:
            continue
        _require(digest not in found)
        found.add(digest)
        review = marco_fr.review(raw, language)
        approved = _collect(review, ask, show)
        if approved:
            changes[member.key] = marco_fr.supplement(review, approved)
            count += len(approved)
    _require(found == set(marco_fr._STOCK))
    return changes, count


def _verify(stream, before, changes):
    codec = XP3ArchiveCodec()
    after = codec.inspect(stream, _CFG)
    _require([(m.key, m.name) for m in before.members] == [(m.key, m.name) for m in after.members])
    _require(sum(a.raw != b.raw for a, b in zip(before.state.records, after.state.records, strict=True))
             == len(changes))
    seen = set()

    @contextmanager
    def output(key):
        with BytesIO() as data:
            yield data
            _require(data.getvalue() == changes[key])
            marco.parse(data.getvalue(), marco.config('fr'))
            seen.add(key)

    codec.read_members(stream, after, tuple(changes), output, _CFG)
    _require(seen == set(changes))


def run(game, destination, language, *, ask=input, show=print):
    """Review with explicit consent. Return the new file or None on cancellation."""
    _require(language in ('ja', 'en'))
    game = paths.validated_local_root(game)
    base = _separate(game, destination)
    data, identity, signed = _source(game)
    if signed:
        show('Signature file present. This unsigned review copy is for local inspection only.')
        show('Do not install it or replace any game files. The original signature stays untouched.')
    source = BytesIO(data)
    codec = XP3ArchiveCodec()
    index = codec.inspect(source, _CFG)
    output = BytesIO()
    codec.rebuild(source, index, {}, output, _CFG)
    _require(output.getvalue() == data)
    changes, count = _review(source, codec, index, language, ask, show)
    token = 'SAVE UNSIGNED' if signed else 'SAVE'
    if not changes or ask(f'Save {count} approved rows to a new folder under {base}? Type {token}: ') != token:
        show('No file written.')
        return None
    output = BytesIO()
    replacements = {key: BytesIO(raw) for key, raw in changes.items()}
    codec.rebuild(source, index, replacements, output, _CFG)
    payload = output.getvalue()
    _verify(BytesIO(payload), index, changes)
    _require(_source(game) == (data, identity, signed))
    folder = _write(_separate(game, base), payload)
    with paths.open_readonly(folder, 'patch.xp3', prevent_changes=True, writable_parents=True) as f:
        _require(f.read(len(payload) + 1) == payload)
        f.seek(0)
        _verify(f, index, changes)
    show(f'Verified {count} approved French rows. SHA-256 {sha256(payload).hexdigest()}')
    return folder / 'patch.xp3'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Absolute installation folder containing the original patch.xp3')
    parser.add_argument('destination', type=Path, help='Existing absolute folder outside the game')
    parser.add_argument('--source', choices=['ja', 'en'], required=True, help='Review language')
    args = parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('Interactive local terminal required. Do not pipe game text or approvals.')
    try:
        path = run(args.game, args.destination, args.source)
    except (KeyboardInterrupt, EOFError):
        print('Review interrupted.', file=sys.stderr)
        return 1
    except (GameAssetError, FormatError, OSError, ValueError):
        print('Review failed. Check the original archive, paths and free space. Discard any unverified output.',
              file=sys.stderr)
        return 1
    if path:
        print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
