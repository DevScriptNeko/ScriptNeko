# SPDX-License-Identifier: GPL-3.0-only
import sys
from copy import deepcopy
from dataclasses import replace
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_marco_xp3 as fixtures
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import psb_plain
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import GameAssetError

from test_nora_speakers import _sample

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_nora_speakers as cli
finally:
    sys.path.pop(0)


def _tree():
    tree = _sample()
    rows = tree['scenes'][0]['texts']
    rows.extend(deepcopy(rows[0]) for _ in range(3))
    rows[-1][0] = rows[-1][3][0]['name'] = 'Different'
    rows[-2][2][1][0] = 'Alias'
    return tree


@pytest.fixture
def case(monkeypatch, tmp_path):
    monkeypatch.setattr(fixtures, '_scenario', _tree)
    raw, template, _ = fixtures.archive(monkeypatch)
    slot = replace(template, title='nora', locale='data-speakers', path='data.xp3')
    monkeypatch.setattr(loc, '_NORA_SPEAKERS', slot)
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    monkeypatch.setattr(cli, '_SLOT', slot)
    game = tmp_path / 'game'
    game.mkdir()
    (game / slot.path).write_bytes(raw)
    return game, raw


def _ask(*answers):
    stream = iter(answers)
    return lambda _: next(stream)


@pytest.mark.parametrize('action', ['', 'yes', 'PREVIEW ', 'SAVE'])
def test_names_hidden_until_explicit_consent(case, tmp_path, action):
    game, raw = case
    log = []
    assert cli.run(game, tmp_path, 'en', ask=_ask(action), show=log.append) is None
    assert log == ['en: 3 groups, 4 explicit labels.', 'No file written.']
    assert list(tmp_path.iterdir()) == [game] and (game / 'data.xp3').read_bytes() == raw


@pytest.mark.parametrize('signed,answer', [(False, 'SAVE'), (True, 'SAVE UNSIGNED')])
def test_private_group_roundtrip_and_no_cross_alias_updates(case, tmp_path, signed, answer):
    game, raw = case
    if signed:
        (game / 'data.xp3.sig').write_bytes(b'signature')
    answers = _ask('PREVIEW', '1', 'Nom', 'YES 1', 'DONE', answer)
    log = []
    path = cli.run(game, tmp_path, 'en', ask=answers, show=log.append)
    assert 'Sky' in ''.join(log) and 'Verified 2 labels.' in log[-1]
    assert not any('wcwait' in s for s in log)
    assert path.parent.parent == tmp_path and path.parent != game and path.name == 'data.xp3'
    assert list(path.parent.iterdir()) == [path]
    assert (game / 'data.xp3').read_bytes() == raw
    if signed:
        assert (game / 'data.xp3.sig').read_bytes() == b'signature'
    codec = XP3ArchiveCodec()
    with path.open('rb') as src, BytesIO() as data:
        idx = codec.inspect(src, cli._CFG)
        codec.read_member(src, idx, idx.members[0].key, data, cli._CFG)
        rows = psb_plain.parse(data.getvalue()).root['scenes'][0]['texts']
        assert [r[2][1][0] for r in rows] == ['Nom', 'Teacher', None, 'Nom', 'Alias', 'Sky']
        assert [r[0] for r in rows] == [r[0] for r in _tree()['scenes'][0]['texts']]
    with pytest.raises(ValueError):
        cli.run(path.parent, tmp_path, 'en', ask=_ask(), show=log.append)


@pytest.mark.parametrize('answers', [
    ('1', 'Nom', 'YES 1', ''), ('1', 'Nom', 'YES 2', 'DONE'),
    ('1', 'Nom', 'YES 1', '1', 'Sky', 'YES 1', 'DONE'),
    ('1', '[cmd]', 'DONE'), ('2', 'Bad\x1b', 'DONE'),
    ('0', '-1', '100', 'bad', '1', '', 'DONE'), ('1', 'Nom', 'YES 1', 'DONE', 'SAVE'),
])
def test_cancel_invalid_or_unsigned_confirmation_leaves_nothing(case, tmp_path, answers):
    game, raw = case
    (game / 'data.sig').write_bytes(b'signature')
    assert cli.run(game, tmp_path, 'en', ask=_ask('PREVIEW', *answers), show=lambda _: None) is None
    assert list(tmp_path.iterdir()) == [game] and (game / 'data.xp3').read_bytes() == raw


def test_reject_wrong_stock_before_showing_names(case, tmp_path):
    game, raw = case
    (game / 'data.xp3').write_bytes(raw[:70] + b'q' + raw[71:])
    with pytest.raises((ValueError, GameAssetError)):
        cli.run(game, tmp_path, 'en', ask=_ask(), show=lambda _: None)
    assert list(tmp_path.iterdir()) == [game]


def test_empty_japanese_projection_is_safe(case, tmp_path, monkeypatch):
    game, _ = case
    from scriptneko.sdk import FormatError

    def empty(*_):
        raise FormatError('empty', 'No names')

    monkeypatch.setattr(cli.nora_speakers, 'review', empty)
    assert cli.run(game, tmp_path, 'ja', ask=_ask(), show=lambda _: None) is None


@pytest.mark.parametrize('language,locale', [('ja', 0), ('zh-CN', 2), ('zh-TW', 3)])
def test_consented_locale_and_japanese_mirror_only(case, tmp_path, language, locale):
    game, _ = case
    answers = ['PREVIEW']
    if language == 'ja':
        answers += ['1', '空']  # rejects using the internal identity as the alias
    answers += ['1', 'A', 'YES 1', '1', 'B', 'YES 1', 'DONE', 'SAVE']
    path = cli.run(game, tmp_path, language, ask=_ask(*answers), show=lambda _: None)
    codec = XP3ArchiveCodec()
    with path.open('rb') as src, BytesIO() as data:
        idx = codec.inspect(src, cli._CFG)
        codec.read_member(src, idx, idx.members[0].key, data, cli._CFG)
        rows = psb_plain.parse(data.getvalue()).root['scenes'][0]['texts']
    for i, row in enumerate(_tree()['scenes'][0]['texts']):
        if i in (0, 3, 4):
            row[2][locale][0] = 'B'
            if language == 'ja':
                row[1] = 'B'
        assert row == rows[i]


def test_revalidate_signature_status_before_writing(case, tmp_path):
    game, original = case
    answers = _ask('PREVIEW', '1', 'A', 'YES 1', 'DONE', 'SAVE')

    def ask(prompt):
        if prompt.startswith('Save a new'):
            (game / 'data.xp3.sig').write_bytes(b'signature')
        return answers(prompt)

    with pytest.raises(ValueError):
        cli.run(game, tmp_path, 'en', ask=ask, show=lambda _: None)
    assert list(tmp_path.iterdir()) == [game] and (game / 'data.xp3').read_bytes() == original


def test_reopen_detects_tampered_copy(case, tmp_path, monkeypatch):
    game, original = case
    verify = cli._verify

    def tamper(folder, *args):
        with (folder / 'data.xp3').open('ab') as stream:
            stream.write(b'extra')
        return verify(folder, *args)

    log = []
    monkeypatch.setattr(cli, '_verify', tamper)
    with pytest.raises(ValueError):
        cli.run(game, tmp_path, 'en', ask=_ask('PREVIEW', '1', 'New', 'YES 1', 'DONE', 'SAVE'), show=log.append)
    assert not any('Verified' in s for s in log)
    assert (game / 'data.xp3').read_bytes() == original


def test_output_is_new_and_external(case, tmp_path, monkeypatch):
    game, raw = case
    child = game / 'child'
    child.mkdir()
    for path in (game, child, child / '..', Path('child')):
        with pytest.raises(ValueError):
            cli.run(game, path, 'en', ask=_ask(), show=lambda _: None)
    monkeypatch.setattr(cli.secrets, 'token_hex', lambda _: 'fixed')
    output = tmp_path / 'Nora-labels-fixed'
    output.mkdir()
    existing = output / 'data.xp3'
    existing.write_bytes(b'old')
    with pytest.raises(OSError):
        cli.run(game, tmp_path, 'en', ask=_ask('PREVIEW', '1', 'Nom', 'YES 1', 'DONE', 'SAVE'),
                show=lambda _: None)
    assert existing.read_bytes() == b'old' and (game / 'data.xp3').read_bytes() == raw


@pytest.mark.parametrize('isatty', [(True, False), (False, True)])
def test_interactive_terminal_required(monkeypatch, tmp_path, isatty):
    monkeypatch.setattr(sys, 'argv', ['test', str(tmp_path), str(tmp_path), '--language', 'en'])
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(isatty=lambda: isatty[0]))
    monkeypatch.setattr(sys, 'stdout', SimpleNamespace(isatty=lambda: isatty[1]))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_prompt_rejects_truncated_overlong_lines_and_eof(monkeypatch):
    monkeypatch.setattr(sys, 'stdin', StringIO('Alias\n'))
    assert cli._prompt('Example') == 'Alias'
    with pytest.raises(EOFError):
        cli._prompt('Example')
    monkeypatch.setattr(sys, 'stdin', StringIO('A' * 513 + '\nSAVE\n'))
    with pytest.raises(ValueError):
        cli._prompt('Example')
