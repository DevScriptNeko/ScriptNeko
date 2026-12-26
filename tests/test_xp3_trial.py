# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
import json

import pytest

from scriptneko.sdk import encode_rgba_png
from test_rewrite_xp3 import fixture
from tools import xp3_trial as cli


@pytest.fixture
def folders(tmp_path):
    a = tmp_path / 'secret-installation'
    b = tmp_path / 'scratch'
    a.mkdir()
    b.mkdir()
    return a, b


def _sample():
    return fixture([('secret-story.ks', [(1, '内緒の話です[p]\n'.encode('utf-8-sig'))]),
                    ('secret-view.png', [(0, encode_rgba_png(2, 1, bytes([45, 70, 38, 255]) * 2))])])


def test_private_real_codec_trial(folders):
    game, workspace = folders
    raw = _sample()
    (game / 'data.xp3').write_bytes(raw)
    result = cli.run(game, workspace, 'ja', 'pl')
    assert result['plan'] and result['inventory_stable'] and not result['runtime_tested']
    assert result['summary']['images'] == result['summary']['lines'] == 1
    proof, = result['evidence']
    assert proof['trials'] == 2
    assert proof['original_sha256'] == proof['noop_sha256'] == (sha256(raw).hexdigest(),)
    assert proof['edited_sha256'] != proof['noop_sha256']
    public = json.dumps(result, ensure_ascii=False)
    assert all(value not in public for value in ('secret', 'data.xp3', '内緒', str(game)))
    assert not list(workspace.iterdir()) and (game / 'data.xp3').read_bytes() == raw


def test_reports_prefix_not_claiming_full_zero_file(folders):
    game, workspace = folders
    for name, data in zip(('data', 'music', 'video', 'bg'), (bytes(19) + b'nonzero', b'', b'XP3', b'X'*32)):
        (game / (name + '.xp3')).write_bytes(data)
    result = cli.run(game, workspace)
    assert result['archive_headers'] == dict(empty=1, zero_prefix=1, short=1, other=1)
    assert result['archives'] == 4 and not result['plan'] and not result['evidence']


def test_refuse_mutation_before_reporting(folders, monkeypatch):
    game, workspace = folders
    path = game / 'data.xp3'
    path.write_bytes(_sample())
    native = cli.scan

    def change(*args, **kwargs):
        result = native(*args, **kwargs)
        path.write_bytes(b'changed')
        return result

    monkeypatch.setattr(cli, 'scan', change)
    with pytest.raises(ValueError):
        cli.run(game, workspace)


def test_refuse_extra_archive_after_scan(folders, monkeypatch):
    game, workspace = folders
    (game / 'data.xp3').write_bytes(_sample())
    native = cli.scan

    def change(*args, **kwargs):
        result = native(*args, **kwargs)
        (game / 'patch.xp3').write_bytes(_sample())
        return result

    monkeypatch.setattr(cli, 'scan', change)
    with pytest.raises(ValueError):
        cli.run(game, workspace)


def test_separate_destination_and_xp3_only(folders):
    game, workspace = folders
    with pytest.raises(ValueError):
        cli.run(game, workspace)
    (game / 'data.xp3').write_bytes(_sample())
    child = game / 'out'
    child.mkdir()
    for path in (game, child):
        with pytest.raises(ValueError):
            cli.run(game, path)
    for ids in ((), ('vn_renpy_container',), ('vn_kirikiri', 'vn_ons')):
        with pytest.raises(ValueError):
            cli._providers(ids)


@pytest.mark.parametrize('bad', ['x', '../ja', 'private name', '\r\n', 'q' * 40, 'ja/JP'])
def test_rejects_non_locale(folders, bad):
    with pytest.raises(ValueError):
        cli.run(*folders, bad, 'en')


def test_proof_redacts_companions_and_checks_consistency():
    initial = {'data.xp3': '0' * 64, 'secret.dll': '1' * 64}
    updated = {**initial, 'data.xp3': 'a' * 64}
    d = dict(bytes=20, members=2, editable=2, trials=2, lines=1, images=1,
             original_sha256=initial, noop_sha256=initial, edited_sha256=updated)
    result = cli._proof(d)
    assert 'secret' not in json.dumps(result) and result['original_sha256'] != result['edited_sha256']
    for changes in (dict(edited_sha256=initial), dict(noop_sha256=updated),
                    dict(edited_sha256={'data.xp3': 'a'*64}), dict(trials=0),
                    dict(edited_sha256={**initial, 'secret.dll': 'private'})):
        with pytest.raises(ValueError):
            cli._proof({**d, **changes})
