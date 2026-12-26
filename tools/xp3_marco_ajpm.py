# SPDX-License-Identifier: GPL-3.0-only
"""Export separate color and byte-plane previews of one reviewed Marco AJPM-A frame."""
import argparse
import os
import secrets
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import locale_xp3, marco_ajpm
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_library import paths
from scriptneko.sdk import GameAssetError, Invocation
from scriptneko.sdk._scope import invocation_scope

_SLOT = next(s for s in locale_xp3.SLOTS if s.title == 'marco' and s.locale == 'data')
_NAMES = ('color-preview.png', 'byte-plane.png')


def _check(ok):
    if not ok:
        raise ValueError('Expected the stock Marco archive, a valid frame and an external folder')


def _outside(game, destination):
    base = paths.validated_local_root(destination)
    _check(all(not parent.samefile(game) for parent in (base, *base.parents)))
    return base


@contextmanager
def _new_folder(game, base):
    directory = 'AJPM-review-' + secrets.token_hex(12)
    out = base / directory
    with paths._pinned_handle(base) as (_, handle):
        _outside(game, base)
        if os.name == 'nt':
            out.mkdir(mode=0o700)
            with paths.pinned_directory(out):
                yield out, lambda name: (out / name).open('xb')
        else:
            os.mkdir(directory, mode=0o700, dir_fd=handle)
            child = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=handle)
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                yield out, lambda name: os.fdopen(os.open(name, flags, 0o600, dir_fd=child), 'wb')
            finally:
                os.close(child)


def run(game, destination, member, frame):
    _check(type(member) is int and member in marco_ajpm.STOCK)
    expected = marco_ajpm.STOCK[member]
    _check(type(frame) is int and 0 <= frame < expected.count)
    game = paths.validated_local_root(game)
    base = _outside(game, destination)
    codec = XP3ArchiveCodec()
    with (invocation_scope(Invocation(surface='game_asset', readonly=True)),
          paths.open_readonly(game, _SLOT.path, prevent_changes=True, writable_parents=True) as src):
        ident = paths.file_identity(src)
        _check(ident['size'] == _SLOT.size)
        index = codec.inspect(src, {'variant': _SLOT.variant})
        _check(index.state.signature.hex() == _SLOT.signature and len(index.state.records) == _SLOT.count
               and member < len(index.state.records))
        record = index.state.records[member]
        _check(record.name.lower().endswith('.amv') and record.original == expected.size
               and 0 < record.stored <= 32 * 1024**2)
        raw = b''.join(codec._decoded_blocks(src, record))
        views = marco_ajpm.views(raw, member, frame)
        _check(paths.file_identity(src) == ident)
        paths.assert_unchanged(game, _SLOT.path, ident)
    hashes = {}
    with _new_folder(game, base) as (out, create):
        for name, png in zip(_NAMES, views, strict=True):
            with create(name) as f:
                _check(f.write(png) == len(png))
                f.flush()
                os.fsync(f.fileno())
            with paths.open_readonly(out, name, prevent_changes=True, writable_parents=True) as source:
                _check(source.read(len(png) + 1) == png)
            hashes[name] = sha256(png).hexdigest()
    return out, hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Absolute installation folder containing the original data.xp3')
    parser.add_argument('destination', type=Path, help='Existing absolute work folder outside the game')
    parser.add_argument('--member', type=int, required=True, choices=sorted(marco_ajpm.STOCK))
    parser.add_argument('--frame', type=int, required=True, help='Zero-based frame 0–29 (328) or 0–2 (329)')
    args = parser.parse_args()
    try:
        folder, hashes = run(args.game, args.destination, args.member, args.frame)
    except (OSError, ValueError, GameAssetError):
        parser.error('Failed to validate or export the selected frame. Discard any partial output.')
    print('Independent static previews only. Byte-plane meaning and engine composition are unverified.')
    print(repr(str(folder)), hashes)


if __name__ == '__main__':
    main()
