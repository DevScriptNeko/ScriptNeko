# SPDX-License-Identifier: GPL-3.0-only
import sys
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_marco_fr as cli
finally:
    sys.path.pop(0)


def test_confirm_per_cell_retry_and_skip():
    row = SimpleNamespace(speaker=None, source='Source', key='one')
    second = SimpleNamespace(speaker='Someone', source='Source', key='two')
    doc = SimpleNamespace(units=(row, second), state=SimpleNamespace(
        source='en', witnesses=((None, 2), ('Nom', 2))))
    answers = iter(['[tag]', '\u202ex', 'One', 'EDIT', 'Two', 'YES', 'Other', 'no'])
    assert cli._collect(doc, lambda _: next(answers), lambda _: None) == {'one': 'Two'}


def test_only_new_folder_and_explicit_file(tmp_path, monkeypatch):
    folder = tmp_path / 'output'
    folder.mkdir()
    monkeypatch.setattr(cli.secrets, 'token_hex', lambda _: 'fixture')
    saved = cli._write(folder, b'synthetic')
    assert (saved / 'patch.xp3').read_bytes() == b'synthetic'
    with pytest.raises(OSError):
        cli._write(folder, b'overwrite')
    assert (saved / 'patch.xp3').read_bytes() == b'synthetic'


def test_reject_in_game_destinations_and_dotdot(tmp_path):
    sub = tmp_path / 'child'
    sub.mkdir()
    for path in (tmp_path, sub, sub / '..', Path('child')):
        with pytest.raises(ValueError):
            cli._separate(tmp_path, path)


def test_reject_linked_destination(tmp_path):
    original = tmp_path / 'game'
    original.mkdir()
    alias = tmp_path / 'alias'
    try:
        alias.symlink_to(original, target_is_directory=True)
    except OSError:
        pytest.skip('Creating symbolic links is unavailable')
    with pytest.raises(ValueError):
        cli._separate(original, alias)


def test_wrong_stock_digest_and_detect_signature(tmp_path, monkeypatch):
    path = tmp_path / 'patch.xp3'
    path.write_bytes(b'old')
    monkeypatch.setattr(cli, '_SLOT', SimpleNamespace(size=3, digest=sha256(b'new').hexdigest()))
    with pytest.raises(ValueError):
        cli._source(tmp_path)
    path.write_bytes(b'new')
    assert cli._source(tmp_path)[2] is False
    (tmp_path / 'patch.xp3.sig').write_bytes(b'fixture')
    assert cli._source(tmp_path)[2] is True


@pytest.mark.parametrize('signed,answer', [(True, 'SAVE'), (False, 'YES'), (True, ''), (False, '')])
def test_final_confirmation_required(tmp_path, monkeypatch, signed, answer):
    game = tmp_path / 'demo'
    game.mkdir()
    monkeypatch.setattr(cli, '_source', lambda _: (b'old', {}, signed))
    monkeypatch.setattr(cli, '_review', lambda *_: ({'one': b'new'}, 1))
    monkeypatch.setattr(cli, 'XP3ArchiveCodec', lambda: SimpleNamespace(
        inspect=lambda *_: None, rebuild=lambda a, b, c, d, e: d.write(b'old')))
    assert cli.run(game, tmp_path, 'ja', ask=lambda _: answer, show=lambda _: None) is None
    assert list(tmp_path.iterdir()) == [game]


def test_refuse_noninteractive_session(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', ['test', str(tmp_path), str(tmp_path), '--source', 'en'])
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(isatty=lambda: False))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
