"""Variable-size native groups must satisfy the same contract on replay."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.vn_auto import catalogue
from scriptneko.vn_auto.scan import Result, scan, validate_plan
from test_nscript_nsp import NAMES, name_table, story
from test_vn_auto_catalogue import nsp, pair, providers


@pytest.mark.parametrize('count', [2, 7, 9, 32, 33])
def test_nsp_uses_native_limits_and_rechecks_names(tmp_path, count):
    folder = (tmp_path / NAMES).parent
    folder.mkdir(parents=True)
    (tmp_path / NAMES).write_bytes(name_table())
    for i in range(1, count):
        (folder / f'session1_{i}.nsp').write_bytes(story())
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    if count > 32:
        assert not result.profile
        return
    assert result.profile and result.lines == result.speaker_lines == count - 1
    assert validate_plan(result.profile) == ('vn_nscript_nsp',)
    proof, = result.evidence
    assert proof['original_sha256'] == proof['noop_sha256'] != proof['edited_sha256']
    item, = result.profile.sources
    assert len(item.files) == count
    with pytest.raises(GameAssetError):
        forged = replace(item.files[-1], name='extra.nsp')
        wrong = replace(item, files=(*item.files[:-1], forged))
        validate_plan(replace(result.profile, sources=(wrong,)))


@pytest.mark.parametrize('source', ['en', 'ja'])
def test_nsp_duplicate_examples_trigger_one_trial(source):
    rows, _ = catalogue._load()
    for count in (2, 7, 8, 9, 32, 33):
        names = [NAMES, *(f'RGD/script/compiled/session1_{n}.nsp' for n in range(1, count))]
        jobs = list(catalogue._jobs(rows, {'.nsp': names}, source, lambda: None))
        assert len(jobs) == int(count <= 32)


def test_game_maker_checks_all_available_scene_references(tmp_path):
    pair(tmp_path)
    folder = tmp_path / 'Club'
    folder.mkdir()
    scene = b'[VAR:NF_Kai]%story.one%'
    (folder / 'x.ute').write_bytes(scene)
    first = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert first.profile and first.lines == 2 and first.speaker_lines == 1
    assert validate_plan(first.profile) == ('vn_gamemaker_red_strings',)
    proof, = first.evidence
    assert proof['original_sha256'] == proof['noop_sha256'] != proof['edited_sha256']
    (folder / 'y.ute').write_bytes(scene)
    second = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert second.profile and second.lines == 2 and not second.speaker_lines
    (tmp_path / 'rogue.ute').write_bytes(scene)
    assert not scan(tmp_path, providers, source_locale='ja', target_locale='pl').profile


def test_nsp_wrapper_preserves_native_names_and_refuses_mixed_games(tmp_path):
    wrapper = tmp_path / 'VN' / 'Game' / 'Release'
    nsp(wrapper)
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert result.nested and result.subroot == 'VN/Game/Release' and result.profile
    assert validate_plan(result.profile) == ('vn_nscript_nsp',)
    assert NAMES in result.evidence[0]['noop_sha256']
    other = tmp_path / 'Second'
    other.mkdir()
    pair(other)
    mixed = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert not mixed.profile and mixed.issues['nested_roots']


def test_language_hints_need_native_header_and_known_slot(tmp_path):
    from test_rewrite_filename_pack import fixture as pack
    from test_rewrite_gmd import fixture as gmd
    for code in ('eng', 'jpn', 'zzz'):
        (tmp_path / f'x_{code}.gmd').write_bytes(gmd(['Original']))
    (tmp_path / 'x_kor.gmd').write_bytes(gmd(['Bad'])[:-1])
    assert scan(tmp_path, providers, source_locale='ja').languages == {'en', 'ja'}
    other = tmp_path / 'other'
    for code in ('ENG', 'KOR', 'CHN', 'JPN', 'XXX'):
        folder = other / 'Data' / code / 'Script'
        folder.mkdir(parents=True)
        data = pack([('chapter.bin', b'Example')])
        (folder / 'Script.pck').write_bytes(data[:26] if code == 'JPN' else data)
    result = scan(other, providers, source_locale='ja', target_locale='en')
    assert result.languages == {'en', 'ko', 'zh'} and not result.profile


@pytest.mark.parametrize('ext,marker', tuple(catalogue._SECONDARY.items()))
def test_text_placeholder_does_not_exclude_verified_other_codec(tmp_path, ext, marker):
    pair(tmp_path)
    path = tmp_path / ('test' + ext)

    def discover(raw):
        path.write_bytes(raw)
        files = {f.name.casefold(): f.name for f in tmp_path.iterdir()}
        return catalogue.discover(tmp_path, files, providers, 'test', 'ja', 'pl',
                                  lambda: None, lambda *args: None, None, Result())

    hit = discover(b'placeholder')
    assert hit.profile and hit.dependencies[path.name]['size'] == len(b'placeholder')
    assert catalogue.dependency_path(path.name)
    assert not catalogue.dependency_path('../' + path.name)
    assert not catalogue.dependency_path('unrelated.bin')
    assert discover(b'').profile
    for raw in (marker, marker[:2], b'MZpayload', b'\0\1', b'a' * 1025):
        assert not discover(raw).profile


@pytest.mark.parametrize('ext', ['.rio', '.ici', '.rpyc'])
def test_never_downgrade_protected_or_compiled_markers(tmp_path, ext):
    assert catalogue._other_archive(tmp_path, {ext: ['nonexistent' + ext]}, lambda: None, {})


def test_package_roles_are_complete_and_directory_local():
    rows, _ = catalogue._load()

    def groups(codec, files, lang='en'):
        row = next(r for r in rows if r['codec_id'] == codec)
        by_ext = {}
        for path in files:
            by_ext.setdefault(catalogue._ext(path), []).append(path)
        return list(catalogue._groups(row, by_ext, lang))

    scenario = ('data/sn.bin', *(f'data/l/{n}.m' for n in range(4)))
    assert groups('vn_cri_iwaihime:scenario-package', (*scenario, 'bonus.bin', 'other.m')) == [scenario]
    assert not groups('vn_cri_iwaihime:scenario-package', (*scenario[:-1], 'other.m'))
    unity = 'vn_unity_container:iffound-en-stream-package'
    duo = ('a/resources.assets', 'a/resources.assets.resS')
    assert groups(unity, (*duo, 'other.assets')) == [duo]
    assert not groups(unity, (duo[0], 'b/resources.assets.resS'))
    aa = 'VN_Data/StreamingAssets/aa/'
    bundle = aa + 'StandaloneWindows64/general-data_assets_all.bundle'
    meta = [aa + n for n in ('catalog.bin', 'settings.json', 'catalog.hash')]
    files = [bundle, *meta, 'VN_Data/resources.assets', 'VN_Data/resources.assets.resS']
    match, = groups('vn_manosaba:native', files + ['VN_Data/stray.json'], 'ja')
    assert set(match) == set(files)
    assert not groups('vn_manosaba:native', files, 'en')
    assert not groups('vn_manosaba:native', files[1:], 'ja')
    assert not groups('vn_manosaba:native', files[:-2] + files[-1:], 'ja')


def test_only_declared_extensions_with_identical_existing_units_can_win():
    def hit(codec, proof, files=('original',)):
        return catalogue._Hit(SimpleNamespace(archive=SimpleNamespace(codec_id=codec), files=files),
                              SimpleNamespace(lines=len(proof), images=0), set(), proof)

    small = hit('vn_cri_iwaihime:scenario-package', {1, 2})
    extension = 'vn_cri_iwaihime:scenario-with-history'
    assert catalogue._extends(hit(extension, {1, 2, 3}), small)
    assert not catalogue._extends(hit(extension, {1, 3, 4}), small)
    assert not catalogue._extends(hit(extension, {1, 2, 3}, ('changed',)), small)
    assert not catalogue._extends(hit('another:reader', {1, 2, 3}), small)


@pytest.mark.parametrize('bad_metadata', [b'{', b'{}', b'{"m_CatalogLocations":null}'])
def test_malformed_addressables_metadata_cannot_interrupt_a_scan(tmp_path, bad_metadata):
    root = tmp_path / 'everlastingflowers_Data'
    aa = root / 'StreamingAssets' / 'aa'
    aa.mkdir(parents=True)
    (aa / 'catalog.json').write_bytes(b'{}')
    (aa / 'settings.json').write_bytes(bad_metadata)
    for name in ('resources.assets', 'sharedassets0.assets'):
        (root / name).write_bytes(b'placeholder' * 8)
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert not result.profile and result.issues['unsupported']


@pytest.mark.parametrize('version', [17, 21, 22])
def test_serialized_metadata_nominates_only_exact_version(version):
    rows = [r for r in catalogue._load()[0] if r['codec_id'] == 'vn_unity_container:serialized']
    header = bytes(8) + version.to_bytes(4, 'big') + bytes(36 if version == 22 else 8)
    pin = rows[0]['config']['unity_version'].encode('ascii')
    matches = [r for r in rows if catalogue._plausible(r, 'data.assets', header + pin + b'\0')]
    assert matches == [rows[0]]
    for bad in (header[:16], header + pin, header + pin + b'+\0'):
        assert not catalogue._plausible(rows[0], 'data.assets', bad)


def test_identical_native_names_in_competing_archives_remain_ambiguous(tmp_path):
    from plugins.vn_innocent_grey import iga
    from test_innocent_grey_native import literal

    def archive(name):
        body = literal('Hello') + b'\x01\x04\0\0'
        directory = b''.join(iga.packed(n) for n in (0, 0, len(body)))
        wire = bytes((x << 1) | 1 for x in name)
        return (b'IGA0abcd\x02\0\0\0\x02\0\0\0' + iga.packed(len(directory)) + directory
                + iga.packed(len(wire)) + wire + iga.encoded_block(body, iga.REVERSED, 0))

    (tmp_path / 'base.iga').write_bytes(archive(b'first.s'))
    single = scan(tmp_path, providers, source_locale='en', target_locale='ja')
    assert single.profile and single.lines == 1
    (tmp_path / 'patch.iga').write_bytes(archive(b'FIRST.s'))
    multiple = scan(tmp_path, providers, source_locale='en', target_locale='ja')
    assert not multiple.profile and multiple.issues['ambiguous'] and multiple.conflicts == 1
    assert 'first.s' not in str(multiple.public())
