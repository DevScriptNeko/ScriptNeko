# SPDX-License-Identifier: GPL-3.0-only
"""Review one shared PIMG block in a stock Nora or Marco XP3, without installing it."""
import argparse
import os
import secrets
import sys
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import locale_xp3, marco_shared
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_library import paths
from scriptneko.sdk import GameAssetError, Invocation, decode_png_rgba, encode_rgba_png
from scriptneko.sdk._scope import invocation_scope

_SLOTS = {slot.title + '-' + Path(slot.path).stem: slot
          for slot in (*locale_xp3._MARCO_GROUPS, locale_xp3._NORA_GROUPS)}
_EDIT = 'editing.png'
_LIMIT = 32 * 1024**2


def _check(ok):
    if not ok:
        raise ValueError('Expected a stock archive, one verified shared slot and an external review folder')


def _outside(game, destination):
    base = paths.validated_local_root(destination)
    _check(all(not game.samefile(parent) for parent in (base, *base.parents)))
    return base


def _signed(game, slot):
    names = [name.casefold() for name, _ in paths.directory_entries(game)]
    _check(names.count(slot.path) == 1)
    return bool({slot.path + '.sig', Path(slot.path).stem + '.sig'}.intersection(names))


@contextmanager
def _new(game, base, purpose, filename):
    """The filename is always an internal constant. Never overwrite or clean up other files."""
    folder = 'PIMG-' + purpose + '-' + secrets.token_hex(12)
    root = base / folder
    with paths._pinned_handle(base) as (_, directory):
        _outside(game, base)
        if os.name == 'nt':
            root.mkdir(mode=0o700)
            with paths.pinned_directory(root), (root / filename).open('xb') as f:
                yield root, f
        else:
            os.mkdir(folder, mode=0o700, dir_fd=directory)
            child = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=directory)
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open(filename, flags, 0o600, dir_fd=child), 'wb') as f:
                    yield root, f
            finally:
                os.close(child)


class _Writer:
    """Hash the writer's sequential stream, optionally saving it in an exclusive new file."""
    def __init__(self, sink=None):
        self.sink = sink
        self.total = 0
        self.digest = sha256()

    def tell(self):
        return self.total

    def seek(self, offset, whence=0):
        _check(self.total == 0 and offset == 0 and whence in (0, 2))
        return 0

    def write(self, data):
        if self.sink is not None:
            _check(self.sink.write(data) == len(data))
        self.digest.update(data)
        self.total += len(data)
        return len(data)


def _members(codec, src, index, cfg, visit):
    @contextmanager
    def receive(key):
        with BytesIO() as data:
            yield data
            visit(key, data.getvalue())

    codec.read_members(src, index, tuple(m.key for m in index.members), receive, cfg)


def _list(codec, src, index, cfg):
    entries, hashes = {}, {}

    def record(key, raw):
        hashes[key] = sha256(raw).digest()
        for item in marco_shared.groups(raw):
            entries[(key, item.slot)] = item

    _members(codec, src, index, cfg, record)
    _check(entries and len(hashes) == len(index.members))
    return entries, hashes


def _select(entries, ask, show):
    for (key, slot), item in entries.items():
        show(f'{key}  slot {slot}  uses {len(item.aliases) + 1}')
    while True:
        answer = ask('Member number and slot, e.g. 4 0 (Enter cancels): ')
        if not answer:
            return None
        values = answer.split()
        if len(values) == 2 and all(len(x) <= 6 and x.isascii() and x.isdecimal() for x in values):
            pair = f'member-{int(values[0]):06d}', int(values[1])
            if pair in entries:
                return pair
        show('Choose one of the listed pairs.')


def _summary(key, item):
    aliases = ', '.join(map(str, item.aliases))
    return f'{key} slot {item.slot}. Owner {item.owner}. All alias layers (zero-based): {aliases}.'


def _load(folder):
    with paths.open_readonly(folder, _EDIT, prevent_changes=True, writable_parents=True) as f:
        ident = paths.file_identity(f)
        _check(33 <= ident['size'] <= _LIMIT)
        raw = f.read(ident['size'] + 1)
        _check(len(raw) == ident['size'] and paths.file_identity(f) == ident)
        return raw


def _edit(game, base, picture, ask, show):
    if ask('Type EXPORT to create a private PNG for this whole group, Enter to cancel: ') != 'EXPORT':
        return None
    original = encode_rgba_png(picture.width, picture.height, picture.pixels)
    with _new(game, base, 'edit', _EDIT) as (folder, f):
        _check(f.write(original) == len(original))
        f.flush()
        os.fsync(f.fileno())
    _check(_load(folder) == original)
    show(f'Edit this local RGBA8 PNG without changing its size: {folder / _EDIT}')
    if ask('Save and close the PNG, then type READY (Enter stops after export): ') != 'READY':
        return None
    png = _load(_outside(game, folder))
    # Do not silently convert a 16-bit editing surface to 8 bits per channel.
    _check(png[24:26] == b'\x08\x06' and png.endswith(b'\x00\x00\x00\x00IEND\xaeB\x60\x82'))
    w, h, rgba = decode_png_rgba(png)
    _check((w, h) == (picture.width, picture.height))
    if rgba == picture.pixels:
        show('The pixels are unchanged.')
        return None
    return folder, sha256(png).hexdigest(), rgba


def _verify(folder, slot, before, key, item, changed, hashes, expected, writer):
    cfg = {'variant': slot.variant}
    with paths.open_readonly(folder, slot.path, prevent_changes=True, writable_parents=True) as f:
        ident = paths.file_identity(f)
        _check(ident['size'] == writer.total)
        digest = sha256()
        for chunk in iter(lambda: f.read(1024**2), b''):
            digest.update(chunk)
        _check(digest.digest() == writer.digest.digest() and digest.hexdigest() != slot.digest)
        f.seek(0)
        fresh = XP3ArchiveCodec()
        after = fresh.inspect(f, cfg)
        _check([(m.key, m.name) for m in before.members] == [(m.key, m.name) for m in after.members])
        altered = [f'member-{i:06d}' for i, (a, b) in enumerate(
            zip(before.state.records, after.state.records, strict=True)) if a.raw != b.raw]
        _check(altered == [key])
        seen = set()

        def compare(member, raw):
            if key == member:
                _check(raw == changed)
                token = replace(item, source_sha256=sha256(raw).hexdigest())
                _check(token in marco_shared.groups(raw))
                _check(marco_shared.read(raw, token).pixels == expected)
            else:
                _check(sha256(raw).digest() == hashes[member])
            seen.add(member)

        _members(fresh, f, after, cfg, compare)
        _check(seen == set(hashes) and paths.file_identity(f) == ident)
        return digest.hexdigest()


def _prompt(prompt):
    print(prompt, end='', flush=True)
    line = sys.stdin.readline(128)
    if not line:
        raise EOFError
    _check(line.endswith('\n'))
    return line.rstrip('\r\n')


def run(game, destination, archive, *, ask=_prompt, show=print):
    """Return (new archive path or None, digest-only evidence and native ordinals)."""
    if ask is _prompt:
        _check(sys.stdin.isatty() and sys.stdout.isatty())
    _check(archive in _SLOTS)
    slot = _SLOTS[archive]
    cfg = {'variant': slot.variant}
    game = paths.validated_local_root(game)
    base = _outside(game, destination)
    signed = _signed(game, slot)
    show(f'{archive}: {slot.path}. Local review only. Never replace the game files.')
    if signed:
        show('Signature detected. The review copy will be unsigned. The original signature stays untouched.')
    report = {'archive': archive, 'signed_source': signed, 'source': slot.digest, 'verified': False}
    with (invocation_scope(Invocation(surface='game_asset', readonly=True)),
          paths.open_readonly(game, slot.path, prevent_changes=True, writable_parents=True) as source):
        ident = paths.file_identity(source)
        _check(ident['size'] == slot.size)
        codec = XP3ArchiveCodec()
        index = codec.inspect(source, cfg)
        noop = _Writer()
        codec.rebuild(source, index, {}, noop, cfg)
        _check(noop.total == slot.size and noop.digest.hexdigest() == slot.digest)
        entries, hashes = _list(codec, source, index, cfg)
        report.update(no_op=noop.digest.hexdigest(), groups=len(entries), pimg=len(hashes))
        show(f'{len(entries)} shared blocks. Stock and no-op SHA-256 {slot.digest}')
        pair = _select(entries, ask, show)
        if pair is None:
            return None, report
        key, _ = pair
        item = entries[pair]
        with BytesIO() as data:
            codec.read_member(source, index, key, data, cfg)
            original = data.getvalue()
        _check(sha256(original).digest() == hashes[key])
        picture = marco_shared.read(original, item)
        _check(marco_shared.rewrite(original, {item: picture.pixels}) == original)
        show(_summary(key, item))
        show(f'{picture.width} x {picture.height} RGBA. PIMG SHA-256 {item.source_sha256}')
        edit = _edit(game, base, picture, ask, show)
        if edit is None:
            return None, report
        folder, png_digest, pixels = edit
        uses = len(item.aliases) + 1
        show(f'Replacement PNG SHA-256 {png_digest}')
        show(_summary(key, item))
        token = f'ALL {uses}'
        if ask(f'Type {token} to approve the owner and every alias above, Enter to cancel: ') != token:
            return None, report
        changed = marco_shared.rewrite(original, {item: pixels})
        marco_shared.verify_edit(original, changed)
        save = 'SAVE UNSIGNED' if signed else 'SAVE'
        if ask(f'Type {save} to write a new {slot.path} under {str(base)!r}, Enter to cancel: ') != save:
            return None, report
        _check(_signed(game, slot) == signed and paths.file_identity(source) == ident)
        paths.assert_unchanged(game, slot.path, ident)
        _check(sha256(_load(_outside(game, folder))).hexdigest() == png_digest)
        with _new(game, base, 'review', slot.path) as (out, stream):
            writer = _Writer(stream)
            codec.rebuild(source, index, {key: BytesIO(changed)}, writer, cfg)
            stream.flush()
            os.fsync(stream.fileno())
        result = _verify(out, slot, index, key, item, changed, hashes, pixels, writer)
        _check(paths.file_identity(source) == ident)
        paths.assert_unchanged(game, slot.path, ident)
    report.update(member=key, slot=item.slot, owner=item.owner, aliases=item.aliases, uses=uses,
                  width=picture.width, height=picture.height, input_pimg=item.source_sha256,
                  output_pimg=sha256(changed).hexdigest(), edited_png=png_digest,
                  rgba=sha256(pixels).hexdigest(), output=result, bytes=writer.total,
                  verified_pimg=len(hashes), retained=slot.count - 1, verified=True)
    show(f'Verified {uses} layer uses and {len(hashes)} PIMG members. Output SHA-256 {result}')
    return out / slot.path, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Absolute installation folder containing the stock archive')
    parser.add_argument('destination', type=Path, help='Existing absolute work folder outside the game')
    parser.add_argument('--archive', choices=sorted(_SLOTS), required=True)
    args = parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('Interactive local terminal required.')
    try:
        path, _ = run(args.game, args.destination, args.archive)
    except (KeyboardInterrupt, EOFError, OSError, ValueError, GameAssetError):
        print('Review interrupted or invalid. Discard any unverified copy.', file=sys.stderr)
        return 1
    print(repr(str(path)) if path else 'No XP3 written.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
