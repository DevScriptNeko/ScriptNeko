# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from struct import pack
from types import SimpleNamespace
import sys
from zlib import adler32

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, MAGIC

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_morgana_hints as cli
finally:
    sys.path.pop(0)


def _script(label='Button hint', line=108):
    text = ('// Placeholder\r\n' * (line - 1) + f';closeButtonHint = "{label}";\r\n'
            + ';closeButtonCaption = "Do not touch";\r\n')
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.mark.parametrize('line', [106, 108])
def test_one_literal_and_unchanged_neighbours(line):
    original = _script(line=line)
    pin = sha256(original).hexdigest()
    assert cli._changed(original, pin, line, 'Button hint') == original
    assert cli._changed(original, pin, line, 'Żółć 日本語') == _script('Żółć 日本語', line)
    with pytest.raises(ValueError):
        cli._changed(original, 'wrong', line, 'Changed')
    for data in (original[2:], original[:-1], _script(line=line + 1), _script('Bad" input'),
                 original + _script(line=1)[2:], original + b'\0\0'):
        with pytest.raises(ValueError):
            cli._changed(data, sha256(data).hexdigest(), line, 'Changed')


@pytest.mark.parametrize('text', [
    None, False, '', '  hint', 'hint ', 'A' * 97, 'a\0b', 'a\tb', 'a\nb', 'a\rb', 'x\ufeffy',
    'x\u202ey', 'a\u200db', 'a\ud800b', '"; injected(); //', 'x\\n', 'x%y', 'x@y', 'x&y',
    'x[y]', 'x{y}', 'x\x60y', 'x<y', 'x;y', 'x$y', 'x#y', '...',
])
def test_unsafe_targets_are_rejected(text):
    raw = _script()
    with pytest.raises(ValueError):
        cli._changed(raw, sha256(raw).hexdigest(), 108, text)


def test_pinned_languages_exclude_the_base_and_other_titles():
    pairs = {(title, locale) for title, locales in cli._PINS.items() for locale in locales}
    assert pairs == {(title, locale) for title in ('morgana', 'requiem')
                     for locale in ('en', 'fr', 'ko', 'ja', 'zh-CN')} | {
                         ('morgana', 'pt-BR'), ('morgana', 'ru'), ('morgana', 'it')}
    slots = [cli._slot(*p) for p in pairs]
    assert len({s.digest for s in slots}) == 13
    assert all(s.path != 'data.xp3' for s in slots)
    for pair in [('morgana', 'base'), ('requiem', 'base'), ('requiem', 'it'), ('marco', 'patch')]:
        with pytest.raises(ValueError):
            cli._slot(*pair)
    with pytest.raises(ValueError):
        cli._read_original(b'fake', replace(slots[0], size=4, digest=sha256(b'fake').hexdigest()))
    with pytest.raises(ValueError):
        cli._read_original(b'fake', slots[0])


def test_exclusive_destination(tmp_path, monkeypatch):
    folder, base = tmp_path / 'game', tmp_path / 'review'
    folder.mkdir()
    base.mkdir()
    inside = folder / 'subdir'
    inside.mkdir()
    for path in (folder, inside, inside / '..', Path('relative')):
        with pytest.raises(ValueError):
            cli._separate(folder, path)
    assert cli._separate(folder, base) == base
    with pytest.raises(ValueError):
        cli._write(base, 'data.xp3', b'fake')
    monkeypatch.setattr(cli.secrets, 'token_hex', lambda n: 'fixture')
    saved = cli._write(base, 'data_zh.xp3', b'one')
    with pytest.raises(OSError):
        cli._write(base, 'data_zh.xp3', b'two')
    assert (saved / 'data_zh.xp3').read_bytes() == b'one'


@pytest.mark.parametrize('extra', ['data_en.xp3.sig', 'data_en.sig', 'Override2.tjs', 'patch.xp3',
                                   'data_en', 'common', 'data_en.signature'])
def test_ambiguous_or_signed_source_rejected_before_body_read(tmp_path, monkeypatch, extra):
    (tmp_path / 'data_en.xp3').write_bytes(b'fake')
    (tmp_path / extra).write_bytes(b'')
    monkeypatch.setattr(cli.paths, 'open_readonly', lambda *args, **kwargs: pytest.fail('must refuse before open'))
    with pytest.raises(ValueError):
        cli._source(tmp_path, cli._slot('morgana', 'en'))


@pytest.mark.parametrize('answers', [('',), ('Button hint',), ('Hint', ''), ('Other', 'save')])
def test_declined_edits_do_not_write(tmp_path, monkeypatch, answers):
    game, out = tmp_path / 'game', tmp_path / 'output'
    game.mkdir()
    out.mkdir()
    monkeypatch.setattr(cli, '_source', lambda *_: (b'archive', {}))
    monkeypatch.setattr(cli, '_read_original', lambda *_: (None, None, _script()))
    monkeypatch.setattr(cli, '_edit', lambda *_: pytest.fail('not confirmed'))
    decisions = iter(answers)
    assert cli.run(game, out, 'requiem', 'en', ask=lambda _: next(decisions), show=lambda _: None) is None
    assert not list(out.iterdir())


def test_approval_revalidates_source_before_writing(tmp_path, monkeypatch):
    game, out = tmp_path / 'game', tmp_path / 'output'
    game.mkdir()
    out.mkdir()
    snapshots = iter([(b'archive', {'id': 42}), (b'archive', {'id': 43})])
    monkeypatch.setattr(cli, '_source', lambda *_: next(snapshots))
    monkeypatch.setattr(cli, '_read_original', lambda *_: (None, None, _script()))
    monkeypatch.setattr(cli, '_edit', lambda *_: b'new archive')
    decisions = iter(('New hint', 'SAVE'))
    with pytest.raises(ValueError):
        cli.run(game, out, 'morgana', 'en', ask=lambda _: next(decisions), show=lambda _: None)
    assert not list(out.iterdir())


def test_rejects_noninteractive_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, 'argv', ['tool', str(tmp_path), str(tmp_path), '--title', 'morgana', '--locale', 'en'])
    monkeypatch.setattr(cli.sys, 'stdin', SimpleNamespace(isatty=lambda: False))
    monkeypatch.setattr(cli, 'run', lambda *_: pytest.fail('not interactive'))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def _synthetic_archive(raw):
    def chunk(tag, body):
        return tag + pack('<Q', len(body)) + body

    def record(name, position, payload):
        size = len(payload)
        info = pack('<IQQH', 0, size, size, len(name)) + name.encode('utf-16-le')
        return chunk(b'File', chunk(b'info', info) + chunk(b'segm', pack('<IQQQ', 0, position, size, size))
                     + chunk(b'adlr', pack('<I', adler32(payload))))

    spare = b'unrelated'
    index = record('other.txt', 40, spare) + record(cli._MEMBER, 40 + len(spare), raw)
    return (MAGIC + pack('<QI', 23, 1) + pack('<BQQ', 128, 0, 40 + len(spare) + len(raw))
            + spare + raw + pack('<BQ', 0, len(index)) + index)


def test_native_reopen_and_modified_output_rejected():
    # No stock archive or relaxed production allowlist is needed for this fixture.
    raw = _script()
    data = _synthetic_archive(raw)
    slot = SimpleNamespace(variant=CHAIN_VARIANT)
    codec = cli.XP3ArchiveCodec()
    state = codec.inspect(cli.BytesIO(data), {'variant': slot.variant}).state
    member = cli._record(state)
    target = _script('A much longer title')
    output = cli._assemble(data, state, member, target)
    cli._verify(output, data, slot, state, member, target)
    with pytest.raises(ValueError):
        cli._verify(output, data, slot, state, member, raw)
    with pytest.raises(ValueError):
        cli._verify(output + b'x', data, slot, state, member, target)
    for pos in (11, 40, len(data) + 1, len(output) - 1):
        bad = bytearray(output)
        bad[pos] ^= 1
        with pytest.raises((ValueError, cli.GameAssetError)):
            cli._verify(bytes(bad), data, slot, state, member, target)
