# SPDX-License-Identifier: GPL-3.0-only
"""Review explicit Nora speaker labels in one locale on a private terminal."""
import argparse
import os
import secrets
import sys
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import locale_xp3, nora, nora_speakers
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_library import paths
from scriptneko.sdk import FormatError, GameAssetError

_SLOT = locale_xp3._NORA_SPEAKERS
_CFG = {'variant': _SLOT.variant}


def _require(ok):
    if not ok:
        raise ValueError('Expected the original Nora archive, approved labels and a separate local destination')


def _separate(game, destination):
    base = paths.validated_local_root(destination)
    _require(all(not game.samefile(parent) for parent in (base, *base.parents)))
    return base


def _signed(game):
    names = [name.casefold() for name, _ in paths.directory_entries(game)]
    _require(names.count('data.xp3') == 1)
    return bool({'data.xp3.sig', 'data.sig'}.intersection(names))


@contextmanager
def _new_output(game, base):
    """Create exclusively and refuse links, collisions and in-game folders."""
    folder = 'Nora-labels-' + secrets.token_hex(12)
    out = base / folder
    with paths._pinned_handle(base) as (_, directory):
        _separate(game, base)
        if os.name == 'nt':
            out.mkdir(mode=0o700)
            with paths.pinned_directory(out), (out / _SLOT.path).open('xb') as f:
                yield out, f
        else:
            os.mkdir(folder, mode=0o700, dir_fd=directory)
            child = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=directory)
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open(_SLOT.path, flags, 0o600, dir_fd=child), 'wb') as f:
                    yield out, f
            finally:
                os.close(child)


class _Writer:
    """Sequential XP3 sink. Verify the no-op stream without storing a second GB."""
    def __init__(self, sink=None):
        self.sink = sink
        self.total = 0
        self.digest = sha256()

    def tell(self):
        return self.total

    def seek(self, offset, whence=0):
        _require(self.total == 0 and offset == 0 and whence in (0, 2))
        return 0

    def write(self, data):
        if self.sink is not None:
            _require(self.sink.write(data) == len(data))
        self.digest.update(data)
        self.total += len(data)
        return len(data)


def _groups(source, codec, index, language):
    docs, groups, hashes = {}, {}, {}
    _require(len(index.members) == _SLOT.stories and sum(m.size for m in index.members) <= 64 * 1024**2)

    @contextmanager
    def collect(key):
        with BytesIO() as data:
            yield data
            raw = data.getvalue()
            hashes[key] = sha256(raw).digest()
            try:
                doc = nora_speakers.review(raw, language)
            except FormatError as exc:
                if exc.diagnostic.code == 'empty':
                    return
                raise
            docs[key] = doc
            for unit, (_, _, actor) in zip(doc.units, doc.state.labels, strict=True):
                groups.setdefault((actor, unit.source), []).append((key, unit.key))

    codec.read_members(source, index, tuple(m.key for m in index.members), collect, _CFG)
    _require(len(hashes) == _SLOT.stories)
    return docs, tuple(groups.items()), hashes


def _choose(language, groups, ask, show):
    """A group is one language, one exact ID and one exact explicit alias."""
    show(f'{language}: {len(groups)} groups, {sum(len(rows) for _, rows in groups)} explicit labels.')
    if not groups or ask('Private terminal only. Type PREVIEW to reveal names, Enter to cancel: ') != 'PREVIEW':
        return {}
    show('Each group covers all listed occurrences of this label for the same actor in this language.')
    show('Internal actor IDs, voices, dialogue and other languages stay unchanged.')
    for number, ((actor, name), rows) in enumerate(groups, 1):
        show(f'{number}. {name!r} (actor {actor!r}, {len(rows)} rows in {len({k for k, _ in rows})} files)')
    approved = {}
    while True:
        action = ask('Group number, DONE to finish, or Enter to cancel all: ')
        if action == 'DONE':
            return approved
        if not action:
            return {}
        if not (len(action) <= 6 and action.isascii() and action.isdecimal() and 1 <= int(action) <= len(groups)):
            show('Choose a listed group number.')
            continue
        i = int(action) - 1
        (actor, name), rows = groups[i]
        show(f'Group {i + 1}: {name!r} (actor {actor!r}, {len(rows)} rows)')
        if i in approved:
            show(f'Currently approved: {approved[i]!r}')
        value = ask('New label for every row in this group (Enter keeps prior decisions): ')
        if not value:
            continue
        if not nora_speakers._valid(value) or (language == 'ja' and value == actor):
            show('Use plain text without markup, control characters or implicit Japanese IDs.')
            continue
        show(f'{name!r} -> {value!r} in {len(rows)} rows.')
        token = f'YES {i + 1}'
        if ask(f'Type {token} to confirm this entire group, or Enter to skip: ') == token:
            if value == name:
                approved.pop(i, None)
            else:
                approved[i] = value


def _prepare(docs, groups, approved):
    edits = {}
    for i, value in approved.items():
        for key, unit in groups[i][1]:
            edits.setdefault(key, {})[unit] = value
    changes = {key: nora_speakers.rewrite(docs[key], values) for key, values in edits.items()}
    return changes, sum(len(values) for values in edits.values())


def _verify(folder, before, changes, hashes, writer):
    codec = XP3ArchiveCodec()
    with paths.open_readonly(folder, _SLOT.path, prevent_changes=True, writable_parents=True) as f:
        ident = paths.file_identity(f)
        _require(ident['size'] == writer.total)
        digest = sha256()
        for block in iter(lambda: f.read(1024**2), b''):
            digest.update(block)
        _require(digest.digest() == writer.digest.digest())
        f.seek(0)
        after = codec.inspect(f, _CFG)
        _require([(m.key, m.name) for m in before.members] == [(m.key, m.name) for m in after.members])
        _require(sum(a.raw != b.raw for a, b in zip(before.state.records, after.state.records, strict=True))
                 == len(changes))
        seen = set()

        @contextmanager
        def compare(key):
            with BytesIO() as data:
                yield data
                raw = data.getvalue()
                if key in changes:
                    _require(raw == changes[key])
                else:
                    _require(sha256(raw).digest() == hashes[key])
                seen.add(key)

        codec.read_members(f, after, tuple(hashes), compare, _CFG)
        _require(seen == set(hashes) and paths.file_identity(f) == ident)
        return digest.hexdigest()


def _prompt(prompt):
    """Avoid adding entered names to a readline history."""
    print(prompt, end='', flush=True)
    line = sys.stdin.readline(512)
    if not line:
        raise EOFError
    _require(line.endswith('\n'))
    return line.rstrip('\r\n')


def run(game, destination, language, *, ask=_prompt, show=print):
    """Require private preview, group confirmations and a final export decision."""
    if ask is _prompt:
        _require(sys.stdin.isatty() and sys.stdout.isatty())
    _require(language in nora._LOCALES)
    game = paths.validated_local_root(game)
    base = _separate(game, destination)
    signed = _signed(game)
    if signed:
        show('Signature detected. Unsigned local review copy only. Never replace the game files.')
    with paths.open_readonly(game, _SLOT.path, prevent_changes=True, writable_parents=True) as source:
        identity = paths.file_identity(source)
        _require(identity['size'] == _SLOT.size)
        codec = XP3ArchiveCodec()
        index = codec.inspect(source, _CFG)
        noop = _Writer()
        codec.rebuild(source, index, {}, noop, _CFG)
        _require(noop.total == _SLOT.size and noop.digest.hexdigest() == _SLOT.digest)
        docs, groups, hashes = _groups(source, codec, index, language)
        approved = _choose(language, groups, ask, show)
        if not approved:
            show('No file written.')
            return None
        changes, count = _prepare(docs, groups, approved)
        show(f'{len(approved)} groups, {count} labels, {len(changes)} files in {language}.')
        token = 'SAVE UNSIGNED' if signed else 'SAVE'
        if ask(f'Save a new archive outside the game under {str(base)!r}? Type {token}: ') != token:
            show('No file written.')
            return None
        _require(_signed(game) == signed and paths.file_identity(source) == identity)
        paths.assert_unchanged(game, _SLOT.path, identity)
        with _new_output(game, base) as (folder, stream):
            out = _Writer(stream)
            codec.rebuild(source, index, {k: BytesIO(v) for k, v in changes.items()}, out, _CFG)
            stream.flush()
            os.fsync(stream.fileno())
        digest = _verify(folder, index, changes, hashes, out)
        _require(paths.file_identity(source) == identity)
        paths.assert_unchanged(game, _SLOT.path, identity)
    show(f'Verified {count} labels. SHA-256 {digest}')
    return folder / _SLOT.path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Absolute installation folder containing the original data.xp3')
    parser.add_argument('destination', type=Path, help='Existing absolute folder outside the game')
    parser.add_argument('--language', required=True, choices=nora._LOCALES)
    args = parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('Interactive local terminal required. Do not pipe names or approvals.')
    try:
        path = run(args.game, args.destination, args.language)
    except (KeyboardInterrupt, EOFError):
        print('Review interrupted. Discard any unverified copy.', file=sys.stderr)
        return 1
    except (GameAssetError, FormatError, OSError, ValueError):
        print('Review failed. Check the original archive, paths and free space. Discard any unverified copy.',
              file=sys.stderr)
        return 1
    if path:
        print(repr(str(path)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
