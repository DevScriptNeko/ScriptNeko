"""Independent scopes and native evidence, using only tiny invented games."""
import struct

import pytest

from scriptneko.vn_auto import catalogue
from scriptneko.vn_auto.scan import scan, validate_plan
from test_vn_auto_catalogue import nsp, pair, providers
from test_vn_auto_loose_files import langs, mv
from test_vn_auto_renpy_tracks import _ACTOR, _BASE, _game
from test_vn_auto_scan import xp3
from test_vn_auto_tyrano import _archive, fixture, framed


def _forbidden(*args):
    pytest.fail('A detection conflict cannot load any codec')


def _kag(root):
    (root / 'story.xp3').write_bytes(xp3([('story.ks', [(1, '例文です[p]\n'.encode('utf-8-sig'))])]))


def _asar(root, raw):
    (root / 'resources').mkdir(parents=True)
    (root / 'resources/app.asar').write_bytes(raw)
    (root / 'version').write_bytes(b'7.1.2')


def test_suffix_alone_cannot_confirm_engine(tmp_path):
    (tmp_path / 'fake.xp3').write_bytes(b'plain text')
    result = scan(tmp_path, providers)
    assert not result.engine and not result.profile
    assert result.public()['candidates_engines'] == ['KiriKiri']


def test_ordinary_launcher_alongside_real_scenario(tmp_path):
    _kag(tmp_path)
    _asar(tmp_path, fixture([('package.json', b'{}'), ('index.html', b'hi')]))
    result = scan(tmp_path, providers, target_locale='pl')
    assert result.profile and result.engine == 'KiriKiri' and result.lines == 1
    assert set(result.dependencies) == {'resources/app.asar'}
    assert not result.candidates_engines
    assert validate_plan(result.profile) == ('vn_kirikiri',)


@pytest.mark.parametrize('bad', [
    fixture([('package.json', b'{}'), ('index.html', b'hi')])[:-1],
    framed(b'{"files":{"index.html":{},"package.json":{"size":1,"offset":"0"}}}') + b'x',
    framed(b'{"files":{"index.html":{"size":2,"offset":"0"},"package.json":{"size":2,"offset":"1"}}}') + b'abc',
], ids=['short', 'missing', 'overlap'])
def test_invalid_launcher_still_competes(tmp_path, bad):
    _kag(tmp_path)
    _asar(tmp_path, bad)
    assert scan(tmp_path, _forbidden).issues == {'ambiguous': 1}


def test_nested_utility_cannot_mask_a_complete_native_package(tmp_path):
    pair(tmp_path)
    _asar(tmp_path / 'utility', fixture([('package.json', b'{}'), ('index.html', b'OK'),
                                        ('js/application.js', b'never run'), ('img/icon.png', b'keep')]))
    result = scan(tmp_path, providers, source_locale='ja')
    assert result.profile and result.lines == 2 and not result.nested
    assert 'utility/resources/app.asar' in result.dependencies


def test_nested_scenario_is_a_rival_even_in_an_apparent_utility(tmp_path):
    pair(tmp_path)
    _asar(tmp_path / 'other', fixture([('package.json', b'{}'), ('index.html', b'OK'),
                                      ('data/scenario/first.ks', b'never run')]))
    assert scan(tmp_path, _forbidden).issues == {'nested_roots': 1}


def test_optional_artwork_budget_cannot_discard_verified_text(tmp_path, monkeypatch):
    pair(tmp_path)
    original = catalogue._jobs

    def jobs(rows, by_ext, source, check, family=None, exclude=()):
        if family:
            for n in range(5):
                yield {'members': [{'kind': 'image'}]}, (f'icon{n}.png',)
        else:
            yield from original(rows, by_ext, source, check, family, exclude)

    monkeypatch.setattr(catalogue, '_MAX_ATTEMPTS', 4)
    monkeypatch.setattr(catalogue, '_jobs', jobs)
    result = scan(tmp_path, providers, source_locale='ja')
    assert result.profile and result.lines == 2 and not result.images and result.issues['limit']
    assert len(result.witnesses) == 2


def test_internal_www_does_not_count_against_folder_limit(tmp_path):
    mv(tmp_path / 'A/B/C')
    result = scan(tmp_path, providers, target_locale='tr')
    assert result.subroot == 'A/B/C' and result.profile and result.lines == 5 and result.images == 1


@pytest.mark.parametrize('target', ['story.rpyc', 'script.rpa'])
def test_language_folder_alone_does_not_confirm_a_runtime(tmp_path, target):
    _game(tmp_path, {'game/tl/japanese/' + target: b'unknown'})
    result = scan(tmp_path, providers, source_locale='ja')
    assert result.languages == {'ja'} and result.issues['track_unavailable']
    assert result.candidates_engines == ("Ren'Py",)
    assert not result.engine and not result.profile


def test_every_dedicated_reader_is_pinned_for_the_real_local_wizard():
    from scriptneko.adapters.folder_discovery import _index
    from scriptneko.vn_auto.scan import ENGINES
    from hashlib import sha256
    from pathlib import Path
    pins = _index()[1]
    root = Path(__file__).resolve().parents[1] / 'plugins'
    for engine in ENGINES:
        for pid in engine.PLUGIN_IDS:
            pin = pins[pid]
            assert pin['files'] and pin['path'] == 'engines/' + pid
            for name, digest in pin['files'].items():
                assert sha256((root / pin['path'] / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('raw', [_archive(), b'\x04\x00', fixture([('tyrano/game.js', b'')])],
                         ids=['tyrano', 'truncated', 'partial'])
def test_second_engine_or_inconclusive_binary_stays_ambiguous(tmp_path, raw):
    _kag(tmp_path)
    _asar(tmp_path, raw)
    result = scan(tmp_path, _forbidden)
    assert result.issues == {'ambiguous': 1}
    assert set(result.candidates_engines) == {'KiriKiri', 'Tyrano/Electron'}


@pytest.mark.parametrize('folder', ['Private Folder', '日本語/Test/VN'])
def test_scoped_plan_and_private_layout(tmp_path, folder):
    root = tmp_path / folder
    _game(root, {'game/story.rpy': _ACTOR + _BASE})
    result = scan(tmp_path, providers)
    assert result.profile and result.lines == 2, result.public()
    assert result.subroot == folder and result.public()['nested'] is True
    assert folder not in str(result.public())
    assert result.witnesses[0]['name'] == 'game/story.rpy'
    assert validate_plan(result.profile) == ('vn_renpy_container',)


@pytest.mark.parametrize('extra', ['other', 'same', 'top'])
def test_reject_competing_installation(tmp_path, extra):
    _game(tmp_path / 'first', {'game/story.rpy': _BASE})
    if extra == 'other':
        nsp(tmp_path / 'also')
    elif extra == 'same':
        _game(tmp_path / 'second', {'game/story.rpy': _BASE})
    else:
        _kag(tmp_path)
    result = scan(tmp_path, _forbidden)
    assert not result.profile and result.issues == {'nested_roots': 1}
    assert "Ren'Py" in result.public()['candidates_engines']


def test_nested_set_and_decoy(tmp_path):
    child = tmp_path / 'private'
    nsp(child)
    (child / 'empty.xp3').write_bytes(b'placeholder')
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert result.profile and result.lines == 7 and result.nested, result.public()
    assert 'empty.xp3' in result.dependencies
    assert validate_plan(result.profile) == ('vn_nscript_nsp',)


def test_one_fully_qualified_script_can_discard_a_text_placeholder(tmp_path):
    _game(tmp_path, {'game/story.rpy': _ACTOR + _BASE, 'demo.xp3': b'placeholder'})
    result = scan(tmp_path, providers)
    assert result.profile and result.lines == 2 and 'demo.xp3' in result.dependencies


def test_nested_scope_and_probe_limits(tmp_path):
    _game(tmp_path / 'a/b/c/d', {'game/story.rpy': _BASE})
    assert not scan(tmp_path, _forbidden).profile
    for i in range(65):
        _game(tmp_path / str(i), {'game/story.rpy': _BASE})
    assert scan(tmp_path, _forbidden).issues == {'limit': 1}


def test_language_options_are_from_complete_slots(tmp_path):
    langs(tmp_path)
    for code in (None, 'en'):
        result = scan(tmp_path, providers, source_locale=code)
        assert not result.profile and result.public()['languages'] == ['de', 'fr']
        assert result.issues == {'language_variant' if code else 'source_language': 1}
    langs(tmp_path, with_index=False)
    assert not scan(tmp_path, providers).languages


def test_base_retry_never_silently_switches_engine(tmp_path):
    _kag(tmp_path)
    assert scan(tmp_path, _forbidden, renpy_base=True).issues == {'track_unavailable': 1}


def test_suggest_only_paired_tables_with_native_rows(tmp_path):
    pair(tmp_path)
    hit = scan(tmp_path, providers, source_locale='en')
    assert hit.languages == {'ja'} and not hit.profile and hit.issues['source_language']
    (tmp_path / 'lang_extra_jp.ini').write_bytes(b'[Game]\nversion=1')
    assert not scan(tmp_path, providers, source_locale='en').languages


def test_incompatible_source_stops_before_activation(tmp_path):
    (tmp_path / '0.utf').write_bytes(
        b'*define\r\ntextgosub *handler\r\ngame\r\n*START\r\nlangen^Example@\r\nlangjp^No edit@\r\n*handler\r\nreturn\r\n')
    hit = scan(tmp_path, providers, source_locale='ja', target_locale='tr')
    assert hit.languages == {'en'} and hit.issues['language_variant']
    assert not hit.profile and not hit.lines and not hit.witnesses and not hit.evidence
    assert scan(tmp_path, providers, source_locale='en', target_locale='tr').lines == 1


def test_split_xp3_layout_only_reports_protection(tmp_path):
    _kag(tmp_path)
    (tmp_path / 'arc').mkdir()
    _kag(tmp_path / 'arc')
    raw = bytearray(xp3([('a.ks', [(0, b'keep')]), ('b.ks', [(0, b'keep')])]))
    struct.pack_into('<I', raw, raw.index(b'info') + 12, 0x80000000)
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers)
    assert result.issues == {'ambiguous': 1, 'xp3_protected': 1}
    assert not result.profile and not result.evidence and not result.lines


@pytest.mark.parametrize('roles', [
    ('data/sn.bin', 'data/l/0.m', 'data/l/1.m', 'data/l/2.m', 'data/l/3.m'),
    ('pac/steam/script.pac', 'pac/steam/table.pac'),
    ('files/script.pak',),
    ('vn_data/streamingassets/aa/settings.json', 'vn_data/streamingassets/aa/catalog.json'),
])
def test_nested_roles_are_bound_to_the_same_parent(roles):
    names = {'game/' + role for role in roles}
    key = 'game/' + roles[0]
    assert catalogue.package_anchor(key, roles[0], names)
    if len(roles) > 1:
        names.remove('game/' + roles[1])
        names.add('other/' + roles[1])
        assert not catalogue.package_anchor(key, roles[0], names)
