"""Host-level tests with shipped engine codecs and no game registrations."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from plugins.vn_kirikiri.plugin import setup as setup_kiri
from plugins.vn_ponscripter.plugin import setup as setup_ons
from plugins.vn_renpy_container.plugin import setup as setup_renpy
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import ArchiveMember, CodecRef, GameAssetError
from scriptneko.game_assets.workspace import _binding
from scriptneko.sdk import PluginContext, encode_rgba_png
from scriptneko.vn_auto.scan import _rules, _trial_text, scan, validate_plan
from test_rewrite_xp3 import fixture as xp3


def providers(ids):
    assets, formats = GameAssetRegistry(), FormatRegistry()
    pid, = ids
    context = PluginContext(pid)
    {'vn_kirikiri': setup_kiri, 'vn_ponscripter': setup_ons, 'vn_renpy_container': setup_renpy}[pid](context)
    for codec in context.archive_codecs.values():
        assets.register_archive_codec(codec)
    for codec in context.image_codecs.values():
        assets.register_image_codec(codec)
    for adapter in context.formats.values():
        formats.register(adapter)
    assert not assets.list_profiles()
    return assets, formats


def test_compact_rules_keep_rare_codecs_and_literal_exclusions():
    # A rare bitmap header must not make thousands of standard images unusable.
    names = [f'p/{index}.bmp' for index in range(500)] + ['[a].bmp', 'b[0].bmp', '.bmp']
    members = tuple(ArchiveMember(str(i), name, 5) for i, name in enumerate(names))
    accepted = {name: ('image', CodecRef('test:bitmap', '1.0.0', dict(format='bmp'))) for name in names[:-3]}
    accepted['[a].bmp'] = 'image', CodecRef('test:exception', '2.0.0')
    rules = _rules(members, accepted)
    assert len(rules) == 2
    for member in members:
        rule = _binding(member, rules)
        if member.name in accepted:
            assert (rule.kind, rule.codec) == accepted[member.name]
        else:
            assert rule is None


def test_large_language_trees_cannot_hide_selected_neighbours_or_leak_assets():
    names = ([f'base/{i}.png' for i in range(300)]
             + [f'tl/en/{i}.png' for i in range(350)]
             + [f'base/[alt]/ja/{i}.png' for i in range(320)]
             + ['base/[alt]/en/keep.png', 'base/a/ja/keep.png', 'tl/readme.txt', '.png'])
    members = tuple(ArchiveMember(str(i), name, 5) for i, name in enumerate(names))
    accepted = {name: ('image', CodecRef('test:bitmap', '1.0.0'))
                for name in names if name.startswith('base/') and '/[alt]/ja/' not in name}
    rule, = _rules(members, accepted)
    assert rule.excludes == ('tl/*', 'base/[[]alt]/ja/*', '.png')
    for member in members:
        assert bool(_binding(member, (rule,))) == (member.name in accepted)


def test_trial_sample_covers_bundled_languages_and_respects_script_variants():
    locales = {path.stem for path in (Path(__file__).resolve().parents[1] / 'locales').glob('*.json')}
    assert {'am', 'pa-Arab', 'yo', 'zh-Hans'} <= locales
    for locale in locales:
        sample = _trial_text(locale)
        assert sample and len(sample) <= 128, locale
    assert _trial_text('pa-Arab-PK') == _trial_text('pa-PK') != _trial_text('pa-Guru')
    assert _trial_text('zh-TW') == _trial_text('zh-Hant-HK') != _trial_text('zh-Hans-TW')
    assert _trial_text('zh-Hans') == _trial_text('zh-SG')
    assert _trial_text('SR-latn-RS') != _trial_text('sr-Cyrl')
    assert _trial_text('pl-Latn-PL') == _trial_text('pl')
    assert _trial_text('en-Cyrl') is None
    assert _trial_text('xx') is None


@pytest.mark.parametrize('target', ['ta-IN', 'pa-Arab', 'yo', 'zh-Hans', 'zh-Hant', 'gu', 'kn', 'ur'])
def test_kag_cp932_must_accommodate_the_script_of_the_target(tmp_path, target):
    original = '*intro\r\n短い台詞です[p]\r\n'.encode('cp932')
    source = tmp_path / 'data.xp3'
    source.write_bytes(xp3([('story.ks', [(1, original)])]))
    assert scan(tmp_path, providers, target_locale='ja').profile
    result = scan(tmp_path, providers, target_locale=target)
    assert not result.profile and 'encoding' in result.issues


def test_kag_cp932_target_is_checked_before_offering_sources(tmp_path):
    original = '*intro\r\n@image storage=Scene.png\r\n短い台詞です[p]\r\n'.encode('cp932')
    image = encode_rgba_png(1, 1, bytes([10, 11, 12, 255]))
    raw = xp3([('story.ks', [(1, original)]), ('bg.png', [(0, image)])])
    source = tmp_path / 'data.xp3'
    source.write_bytes(raw)
    rejected = scan(tmp_path, providers, target_locale='pl')
    assert not rejected.profile and 'encoding' in rejected.issues
    unknown = scan(tmp_path, providers, target_locale='bn-BD')
    assert not unknown.profile and 'encoding' in unknown.issues
    assert scan(tmp_path, providers, target_locale='en-US').profile
    progress = []
    result = scan(tmp_path, providers, target_locale='ja',
                  progress=lambda done, total: progress.append((done, total)))
    assert len({done for done, _ in progress}) >= 6
    assert (len(raw) * 20 // 100, len(raw)) in progress
    assert (len(raw) * 45 // 100, len(raw)) in progress
    assert all(0 <= done <= total == len(raw) for done, total in progress)
    assert progress == sorted(progress)
    assert result.engine == 'KiriKiri'
    assert (result.lines, result.speaker_lines, result.images) == (1, 0, 1)
    assert result.evidence[0]['trials'] == 2
    assert result.evidence[0]['noop_sha256'] == sha256(raw).hexdigest()
    assert result.evidence[0]['edited_sha256'] != sha256(raw).hexdigest()
    assert source.read_bytes() == raw
    assert validate_plan(result.profile) == ('vn_kirikiri',)
    with pytest.raises(GameAssetError):
        validate_plan(replace(result.profile, name='Changed after the scan'))


def test_ons_utf8_accepts_the_samples_for_all_bundled_languages(tmp_path):
    source = tmp_path / '0.utf'
    raw = b'*define\r\ntextgosub *handler\r\ngame\r\n*START\r\nlangen^Example@\r\n*handler\r\nreturn\r\n'
    source.write_bytes(raw)
    for path in (Path(__file__).resolve().parents[1] / 'locales').glob('*.json'):
        result = scan(tmp_path, providers, target_locale=path.stem)
        assert result.profile and result.lines == 1, path.stem
        proof, = result.evidence
        assert proof['original_sha256'] == proof['noop_sha256'] != proof['edited_sha256']
    assert source.read_bytes() == raw


def test_ons_wrong_source_does_not_rebuild_optional_graphics(tmp_path, monkeypatch):
    from scriptneko.vn_auto import scan as scanner
    from test_vn_auto_ons import _archive

    (tmp_path / '0.utf').write_bytes(
        b'*define\r\ntextgosub *handler\r\ngame\r\n*START\r\nlangen^Example@\r\n*handler\r\nreturn\r\n')
    (tmp_path / 'arc.nsa').write_bytes(_archive())
    called = []
    original = scanner._qualify

    def trace(engine, path, *args, **kwargs):
        called.append(path)
        return original(engine, path, *args, **kwargs)

    monkeypatch.setattr(scanner, '_qualify', trace)
    rejected = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert called == ['0.utf'] and rejected.languages == {'en'} and rejected.issues['language_variant']
    assert not rejected.profile and not rejected.evidence and not rejected.images and not rejected.lines
    called.clear()
    accepted = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert called == ['0.utf', 'arc.nsa'] and accepted.profile and accepted.images == 1


def test_ons_binds_only_the_explicit_source_language(tmp_path):
    (tmp_path / '0.utf').write_bytes(
        b'*define\r\ntextgosub *handler\r\ngame\r\n*START\r\nlangen^Example@\r\nlangjp^No edit@\r\n*handler\r\nreturn\r\n')
    result = scan(tmp_path, providers, target_locale='tr')
    assert result.profile and result.profile.source_locales == ('en',)
    assert result.lines == 1 and not result.speaker_lines
    assert validate_plan(result.profile) == ('vn_ponscripter',)


def test_system_only_archive_never_decodes_thousands_of_unusable_images(tmp_path):
    scenario = '例文です[p]\n'.encode('utf-8-sig')
    (tmp_path / 'data.xp3').write_bytes(xp3([
        ('gsys/plugin/test.ks', [(1, scenario)]), ('art.png', [(0, b'not required')])]))
    assets, formats = providers(('vn_kirikiri',))
    read = assets.read_members

    def scripts_only(codec, stream, index, keys, consumer, config):
        assert [m.name for m in index.members if m.key in keys] == ['gsys/plugin/test.ks']
        return read(codec, stream, index, keys, consumer, config)

    assets.read_members = scripts_only
    result = scan(tmp_path, lambda _: (assets, formats))
    assert not result.profile and result.issues['no_dialogue']
    assert not result.lines and not result.images and not result.evidence


def test_loose_scripts_have_visible_progress_before_large_image_archives(tmp_path):
    from test_rewrite_renpy_container import fixture as rpa
    from test_rewrite_rpyc import fixture as rpc2, say, text

    (tmp_path / 'renpy').mkdir()
    (tmp_path / 'game').mkdir()
    (tmp_path / 'renpy/__init__.py').write_bytes(b'version_tuple = (7, 3, 5, vc_version)\n')
    (tmp_path / 'renpy/vc_version.py').write_bytes(b'vc_version = 606\n')
    compiled = rpc2([say(text('Standalone text'))], variant='rpc2')
    (tmp_path / 'game/story.rpyc').write_bytes(compiled)
    png = encode_rgba_png(1, 1, bytes([10, 23, 45, 255]))
    raw = rpa([('art.png', png), ('other.bin', bytes(100 * len(compiled)))], protocol=2)
    (tmp_path / 'game/data.rpa').write_bytes(raw)
    events = []
    result = scan(tmp_path, providers, progress=lambda done, total: events.append((done, total)))
    assert result.profile and result.lines == result.images == 1
    assert [s.name for s in result.profile.sources] == ['game/story.rpyc', 'game/data.rpa']
    size = len(compiled) + len(raw)
    assert all(0 <= done <= total == size for done, total in events)
    assert events == sorted(events)
    assert (size // 5, size) in events
    assert any(size // 20 <= done < size // 5 for done, _ in events)


def test_archived_source_is_ignored_only_when_both_loader_witnesses_match(tmp_path, monkeypatch):
    from scriptneko.vn_auto import renpy
    from test_rewrite_renpy_container import fixture as rpa
    from test_rewrite_rpyc import fixture as rpc2, say, text

    (tmp_path / 'renpy').mkdir()
    (tmp_path / 'game').mkdir()
    (tmp_path / 'renpy/__init__.py').write_bytes(b'version_tuple = (6, 99, 14, 3, vc_version)\n')
    (tmp_path / 'renpy/vc_version.py').write_bytes(b'vc_version = 3347\n')
    compiled = rpc2([say(text('Standalone text'))], variant='rpc2')
    (tmp_path / 'game/story.rpyc').write_bytes(compiled)
    archive = tmp_path / 'game/script.rpa'
    archive.write_bytes(rpa([('story.rpy', b'not loaded')], protocol=2))
    expected = {key: sha256(key.encode()).hexdigest() for key in renpy._ARCHIVED_SOURCE_SKIP}
    monkeypatch.setattr(renpy, '_ARCHIVED_SOURCE_SKIP', expected)
    for key in expected:
        rejected = scan(tmp_path, providers)
        assert not rejected.profile and rejected.issues['ambiguous']
        (tmp_path / key).write_bytes(key.encode())
    allowed = scan(tmp_path, providers)
    assert allowed.profile and allowed.lines == 1
    assert set(expected) <= allowed.dependencies.keys()
    assert [s.name for s in allowed.profile.sources] == ['game/story.rpyc']
    archive.write_bytes(rpa([('story.rpyc', compiled)], protocol=2))
    assert not scan(tmp_path, providers).profile
    archive.write_bytes(rpa([('story.rpy', b'not loaded')], protocol=2))
    (tmp_path / 'renpy/loader.py').write_bytes(b'modified')
    assert not scan(tmp_path, providers).profile


def test_renpy_separates_language_variants_from_unreadable_files(tmp_path):
    from test_rewrite_renpy_container import fixture as rpa
    from test_rewrite_rpyc import fixture as rpc2, say, text

    (tmp_path / 'renpy').mkdir()
    (tmp_path / 'renpy/__init__.py').write_bytes(b'version_tuple = (7, 3, 5, vc_version)\n')
    (tmp_path / 'renpy/vc_version.py').write_bytes(b'vc_version = 606\n')
    (tmp_path / 'game/tl/japanese').mkdir(parents=True)
    (tmp_path / 'game/tl/japanese/story.rpy').write_bytes(b'ignored')
    (tmp_path / 'game/tl/japanese/story.rpyc').write_bytes(b'ignored cache')
    (tmp_path / 'game/lang-es.rpa').write_bytes(b'ignored')
    compiled = rpc2([say(text('One line'))], variant='rpc2')
    (tmp_path / 'game/main.rpa').write_bytes(rpa([
        ('story.rpyc', compiled), ('tl/english/story.rpyc', compiled),
        ('tl/english/intro.png', b'ignored'), ('bad.png', b'broken')], protocol=2))
    result = scan(tmp_path, providers, target_locale='pl')
    assert result.profile and result.lines == 1 and not result.images
    assert result.issues == {'language_variant': 4, 'unsupported': 1}
    assert result.public()['skipped'] == 5


def test_oversized_rpa_has_separate_limit_and_checks_temporary_space(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from scriptneko.vn_auto import scan as scanner
    from test_rewrite_renpy_container import fixture as rpa
    from test_rewrite_rpyc import fixture as rpc2, say, text

    (tmp_path / 'renpy').mkdir()
    (tmp_path / 'renpy/__init__.py').write_bytes(b'version_tuple = (7, 3, 5, vc_version)\n')
    (tmp_path / 'renpy/vc_version.py').write_bytes(b'vc_version = 606\n')
    (tmp_path / 'game').mkdir()
    compiled = rpc2([say(text('Private dialogue'))], variant='rpc2')
    raw = rpa([('intro.rpyc', compiled)], protocol=2)
    (tmp_path / 'game/main.rpa').write_bytes(raw)
    monkeypatch.setattr(scanner, '_MAX_FILE', len(raw) - 1)
    monkeypatch.setattr(scanner, '_MAX_RPA', len(raw))
    assert scan(tmp_path, providers).profile
    with monkeypatch.context() as limited:
        limited.setattr(scanner, 'disk_usage', lambda _: SimpleNamespace(free=0))
        denied = scan(tmp_path, providers)
        assert not denied.profile and denied.issues['limit']
    monkeypatch.setattr(scanner, '_MAX_RPA', len(raw) - 1)
    denied = scan(tmp_path, providers)
    assert not denied.profile and denied.issues['limit']


def test_rio_requires_matching_sidecar_and_never_opens_payload(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail('A RIO hint may not open files or load codecs')

    monkeypatch.setattr('scriptneko.vn_auto.scan.open_readonly', forbidden)
    (tmp_path / 'game.RIO').write_bytes(b'opaque')
    (tmp_path / 'other.rio.ici').write_bytes(b'')
    assert scan(tmp_path, forbidden).issues == {'unrecognized': 1}
    (tmp_path / 'game.rio.ici').write_bytes(b'')
    r = scan(tmp_path, forbidden)
    assert r.engine == 'RIO' and not r.profile and not r.evidence
    assert r.issues == {'rio_unsupported': 1}


def test_muvluv_steam_layout_is_only_a_hint_for_one_complete_root(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('A layout hint may not open files or load codecs')

    monkeypatch.setattr('scriptneko.vn_auto.scan.open_readonly', forbidden)
    for filename in ('MuvLuv16.exe', 'steam_appid.txt', 'muvluv16.RIO',
                     'muvluv16.rio.002', 'muvluv16.rio.ici'):
        (tmp_path / filename).touch()
    assert scan(tmp_path, forbidden).issues == {'rio_unsupported': 1}
    (tmp_path / 'muvluv16.rio.ruo1').touch()
    result = scan(tmp_path, forbidden)
    assert result.engine == 'rUGP (RIO)' and result.issues == {'muvluv_rio': 1}
    assert not result.profile and not result.evidence and not result.lines
    (tmp_path / 'alternative16.rio').touch()
    assert scan(tmp_path, forbidden).issues == {'rio_unsupported': 1}


def test_muvluv_directors_cut_is_not_a_standalone_game(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('A patch hint may not open files or load codecs')

    monkeypatch.setattr('scriptneko.vn_auto.scan.open_readonly', forbidden)
    (tmp_path / 'muvluv16.rio.DRCRUO1').touch()
    assert scan(tmp_path, forbidden).issues == {'unrecognized': 1}
    (tmp_path / 'muvluv16.exe').touch()
    (tmp_path / 'Ages3ResT.dll').touch()
    result = scan(tmp_path, forbidden)
    assert result.engine == 'rUGP (RIO)' and result.issues == {'muvluv_patch': 1}
    assert not result.profile and not result.evidence and not result.lines
    (tmp_path / 'muvluv16.rio').touch()
    (tmp_path / 'muvluv16.rio.ici').touch()
    assert scan(tmp_path, forbidden).issues == {'rio_unsupported': 1}


@pytest.mark.parametrize('bad_name', [False, True])
def test_rejected_xp3_detects_protection_in_a_later_record(tmp_path, bad_name):
    import struct

    raw = bytearray(xp3([('first.ks', [(0, b'first')]), ('second.ks', [(0, b'no access')])]))
    start = raw.index(b'info') + 12
    if bad_name:
        struct.pack_into('<H', raw, start + 20, 7)
    else:
        struct.pack_into('<Q', raw, start + 4, 17)
    file = tmp_path / 'data.xp3'
    file.write_bytes(raw)
    assert 'xp3_protected' not in scan(tmp_path, providers).issues
    struct.pack_into('<I', raw, raw.index(b'info', start) + 12, 0x80000000)
    file.write_bytes(raw)
    r = scan(tmp_path, providers)
    assert r.engine == 'KiriKiri' and r.issues['xp3_protected'] == 1
    assert not r.profile and not r.evidence and not r.lines


def test_unrecognized_or_mixed_root_does_not_load_codecs(tmp_path):
    def forbidden(*args):
        pytest.fail('Loaded a codec for an unknown or ambiguous root')

    (tmp_path / 'game.exe').write_bytes(b'MZ')
    assert scan(tmp_path, forbidden).issues == {'unrecognized': 1}
    (tmp_path / 'archive.xp3').write_bytes(b'unknown')
    (tmp_path / '0.utf').write_bytes(b'unknown')
    assert scan(tmp_path, forbidden).issues == {'ambiguous': 1}


@pytest.mark.parametrize('name', ['data.xp3', '0.utf'])
def test_sibling_game_installations_are_not_combined(tmp_path, name):
    for folder in ('demo', 'full'):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_bytes(b'uninspected')
    result = scan(tmp_path, lambda _: pytest.fail('Loaded a codec for sibling games'))
    assert not result.profile and result.issues == {'ambiguous': 1}


@pytest.mark.parametrize('bad_stage', ['noop', 'edited'])
def test_corrupt_container_writer_cannot_qualify_a_game(tmp_path, bad_stage):
    raw = xp3([('story.ks', [(1, '例文です[p]\n'.encode('utf-8-sig'))]), ('retain.dat', [(0, b'keep')])])
    path = tmp_path / 'game.xp3'
    path.write_bytes(raw)
    assets, formats = providers(('vn_kirikiri',))
    rebuild = assets.rebuild

    def faulty(codec, stream, index, replacements, output, config):
        rebuild(codec, stream, index, replacements, output, config)
        if (bad_stage == 'noop') == (not replacements):
            output.seek(0)
            output.write(b'DAMAGED')

    assets.rebuild = faulty
    result = scan(tmp_path, lambda _: (assets, formats))
    assert not result.profile and not result.lines and not result.evidence
    assert 'roundtrip' in result.issues
    assert path.read_bytes() == raw
