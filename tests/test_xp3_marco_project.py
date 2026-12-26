# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary project export plus an explicit review of absent FR slots."""
import sys
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_marco_xp3 as fixture
from PIL import Image
from plugins.vn_kirikiri import marco, marco_fr
from scriptneko.sdk import GameAssetError, Invocation
from scriptneko.sdk._scope import invocation_scope
from test_marco_fr import _stock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_marco_project as cli
finally:
    sys.path.pop(0)


@pytest.fixture()
def pair(tmp_path, monkeypatch):
    scn = _stock(monkeypatch)
    monkeypatch.setattr(fixture, '_psb', lambda _: scn)
    data, slot, _ = fixture.archive(monkeypatch)
    monkeypatch.setattr(cli.stock, '_SLOT', slot)
    # This two-member synthetic archive has no filename collision.
    monkeypatch.setattr(cli, '_AMBIGUOUS', 'member-000000')
    game, exported = tmp_path / 'game', tmp_path / 'project'
    game.mkdir()
    exported.mkdir()
    (game / 'patch.xp3').write_bytes(data)
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        index, _ = cli._read(data)
        codec = cli.RasterImageCodec('vn_kirikiri:png')
        png = {'format': 'png'}
        a = codec.decode(fixture.PNG, png)
        image = codec.encode(a, {a.frames[0].frame_id: fixture.NEW_PNG}, png)
        doc = marco.parse(scn, cli._FR)
        key = doc.units[0].key
        text = marco.render(doc, {key: 'Nowa kwestia'}, cli._FR)
        project = cli._build(data, index, {'member-000001': text, 'member-000002': image})
    (exported / 'patch.xp3').write_bytes(project)
    return SimpleNamespace(game=game, exported=exported, dest=tmp_path, data=data,
                           scn=scn, index=index, key=key, image=image, project=project)


def _run(p, answers, source='en', show=lambda _: None):
    it = iter(answers)
    return cli.run(p.game, p.exported, p.dest, source, 'pl', ask=lambda _: next(it), show=show)


@pytest.mark.parametrize('source', ['ja', 'en'])
@pytest.mark.parametrize('signed', [True, False])
def test_review_changes_only_confirmed_missing_slots(pair, source, signed):
    p = pair
    if signed:
        (p.game / 'patch.sig').write_bytes(b'signature')
    answers = ['PREVIEW', '[bad]', '\u202ex', 'Again', 'EDIT', 'Niebo', 'YES', 'Skip me', '',
               'SAVE UNSIGNED' if signed else 'SAVE']
    path, summary = _run(p, answers, source)
    assert path.name == 'patch.xp3'
    assert list(path.parent.iterdir()) == [path]
    assert summary['approved'] == summary['remaining'] == 1
    assert summary['project_text_edits'] == summary['project_images'] == 1
    assert 'Niebo' not in repr(summary)
    assert (p.game / 'patch.xp3').read_bytes() == p.data
    assert (p.exported / 'patch.xp3').read_bytes() == p.project
    if signed:
        assert (p.game / 'patch.sig').read_bytes() == b'signature'
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        _, members = cli._read(path.read_bytes())
    assert members['member-000002'] == p.image
    raw = members['member-000001']
    french = cli._rows(raw)
    assert french[p.key][0] == 'Nowa kwestia'
    assert french['fr-scene-0-texts-1'] == ('Niebo', 'Ciel')
    assert 'fr-scene-0-texts-2' not in french
    for language in ('ja', 'en', 'zh-CN', 'zh-TW'):
        cfg = marco.config(language)
        assert marco.parse(p.scn, cfg).units == marco.parse(raw, cfg).units


@pytest.mark.parametrize('answers', [
    [''], ['PREVIEW', '', ''], ['PREVIEW', 'Yes', 'YES', '', ''], ['PREVIEW', 'Yes', 'YES', '', 'SAVE UNSIGNED']
])
def test_no_implicit_writes_or_unapproved_preview(pair, answers):
    seen = []
    output, _ = _run(pair, answers, show=seen.append)
    assert output is None
    if answers == ['']:
        assert not any('Cloud' in item or 'Ciel' in item for item in seen)
    assert not list(pair.dest.glob('Marco-FR-*'))
    assert (pair.exported / 'patch.xp3').read_bytes() == pair.project


def test_signed_source_needs_distinct_confirmation(pair):
    (pair.game / 'patch.xp3.sig').write_bytes(b'sig')
    assert _run(pair, ['PREVIEW', 'Ok', 'YES', '', 'SAVE'])[0] is None
    assert not list(pair.dest.glob('Marco-FR-*'))


@pytest.mark.parametrize('mode', ['preapproved', 'other-language', 'malformed', 'stale-signature', 'collision'])
def test_unexpected_changes_rejected_before_review(pair, mode, monkeypatch):
    p = pair
    if mode == 'collision':
        monkeypatch.setattr(cli, '_AMBIGUOUS', 'member-000002')
    elif mode == 'stale-signature':
        (p.exported / 'patch.sig').write_bytes(b'sig')
    elif mode == 'malformed':
        (p.exported / 'patch.xp3').write_bytes(p.project + b'x')
    else:
        if mode == 'preapproved':
            doc = marco_fr.review(p.scn, 'ja')
            scn = marco_fr.supplement(doc, {doc.units[0].key: 'Already added'})
        else:
            cfg = marco.config('en')
            doc = marco.parse(p.scn, cfg)
            scn = marco.render(doc, {doc.units[0].key: 'Wrong track'}, cfg)
        exported = cli._build(p.data, p.index, {'member-000001': scn})
        (p.exported / 'patch.xp3').write_bytes(exported)
    with pytest.raises((ValueError, GameAssetError)):
        _run(p, [])
    assert not list(p.dest.glob('Marco-FR-*'))


@pytest.mark.parametrize('name', ['game', 'exported'])
def test_detect_replaced_input_after_approval(pair, name):
    p = pair
    path = getattr(p, name) / 'patch.xp3'

    def choices():
        yield from ['PREVIEW', '', 'New line', 'YES']
        path.write_bytes(b'changed')
        yield 'SAVE'

    with pytest.raises(ValueError):
        _run(pair, choices())
    assert not list(p.dest.glob('Marco-FR-*'))


@pytest.mark.parametrize('field', ['game', 'exported'])
def test_output_cannot_be_under_input(pair, field):
    pair.dest = getattr(pair, field)
    with pytest.raises(ValueError):
        _run(pair, [])


def test_noop_export_and_unnamed_slot(pair):
    (pair.exported / 'patch.xp3').write_bytes(pair.data)
    output, report = _run(pair, ['PREVIEW', '', 'Chmura', 'YES', 'SAVE'])
    assert report['project_text_edits'] == report['project_images'] == 0
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        _, changed = cli._read(output.read_bytes())
    assert cli._rows(changed['member-000001'])['fr-scene-0-texts-2'] == ('Chmura', None)


def test_terminal_only(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['test', '.', '.', '.', '--target', 'fr', '--source', 'ja'])
    monkeypatch.setattr(sys, 'stdin', StringIO('hello\n'))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert cli._prompt('') == 'hello'
    with pytest.raises(EOFError):
        cli._prompt('')


def test_allow_only_standard_jpeg_header_and_one_scan():
    buf = BytesIO()
    with Image.new('RGB', (288, 162), (0, 0, 0)) as image:
        image.save(buf, format='JPEG', quality=80)
    raw = buf.getvalue()
    edited = cli.seven_days_jpeg.build(raw, b'\x10\x20\x30\xff' * (288 * 162), marco=True)
    cli._image('example.jpg', raw, edited)
    for changed in (raw, edited + b'extra\xff\xd9', edited[:-2], edited[:2] + b'\xff\xfe\x00\x03x' + edited[2:]):
        with pytest.raises(ValueError):
            cli._image('example.jpg', raw, changed)
