"""Synthetic fixtures only. No game executable, library or game profile is loaded."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri.scenario import KagScenario
from plugins.vn_kirikiri.tlg5 import Native, VARIANT, encode
from scriptneko.formats import FormatError
from scriptneko.game_assets.contracts import GameAssetError, NativeFile, profile_from_dict, profile_to_dict
from scriptneko.sdk import decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import kirikiri, kunado
from scriptneko.vn_auto.model import Binding
from scriptneko.vn_auto.probes import probe
from scriptneko.vn_auto.scan import Result, _plan, scan, validate_plan
from test_rewrite_xp3 import fixture
from test_vn_auto_catalogue import providers
from test_vn_auto_xp3_plain import FILES

NM = {'variant': 'kag-nm-literal-v1', 'encoding': 'utf-8-sig'}


@pytest.mark.parametrize('boundary', ['np', 'wvl', 'l', 'wveh'])
def test_layout_specific_direct_attribution_and_narration(tmp_path, boundary):
    data = ('*intro\r\n[nm t="Aki" s=unit_123]Good morning![' + boundary +
            ']Quiet outside.[l]\r\n[nm t=夏]Bye.[np]\r\n').encode('utf-8-sig')
    doc = KagScenario().parse(data, NM)
    assert [(u.speaker, u.source) for u in doc.units] == [
        ('Aki', 'Good morning!'), (None, 'Quiet outside.'), ('夏', 'Bye.')]
    changed = KagScenario().render(doc, {doc.units[0].key: 'Cześć!'}, NM)
    assert changed == data.replace(b'Good morning!', 'Cześć!'.encode())
    assert KagScenario().parse(changed, NM).units == (replace(doc.units[0], source='Cześć!'), *doc.units[1:])
    plain = KagScenario().parse(data, dict(NM, variant='kag-text-v1'))
    assert all(unit.speaker is None for unit in plain.units)
    original = fixture([('scenario/test.ks', [(1, data)])])
    (tmp_path / 'data.xp3').write_bytes(original)
    assert not scan(tmp_path, providers, target_locale='pl').speaker_lines
    for p in ('g_senjou_no_maou.exe', 'g_senjou_no_maou.cf'):
        (tmp_path / p).touch()
    r = scan(tmp_path, providers, target_locale='pl')
    assert r.profile and validate_plan(r.profile) == ('vn_kirikiri',)
    assert r.lines == 3 and r.speaker_lines == 2
    assert r.evidence[0]['noop_sha256'] == sha256(original).hexdigest()
    assert r.evidence[0]['edited_sha256'] != sha256(original).hexdigest()
    assert (tmp_path / 'data.xp3').read_bytes() == original


@pytest.mark.parametrize('prefix', [
    '[nm s=who_01]', '[nm t=&alias]', '[nm t="&dynamic"]', '[nm t="A" t="B"]',
    '[nm t="A"]\n', '[nm t="A"][np]', '[nm t="A"][font size=30]',
    '[ignore][nm t="A"]Hidden[endignore]', ';[nm t="A"]\n',
    '[iscript]\n[nm t="A"]\n[endscript]\n', '[[nm t="A"]',
])
def test_dynamic_or_nonadjacent_names_do_not_leak_into_dialogue(prefix):
    data = (prefix + 'Narrator.[np]').encode('utf-8-sig')
    with pytest.raises(FormatError):
        KagScenario().parse(data, NM)


@pytest.mark.parametrize('slot', ['en', 'zh-CN', 'zh-TW'])
def test_package_scope_and_pins(slot):
    item = kunado.package(slot)
    profile = _plan(kirikiri, (item,), 'Synthetic')
    assert profile.source_locales == (slot,)
    assert validate_plan(profile_from_dict(profile_to_dict(profile))) == ('vn_kirikiri',)
    assert len(item.rules) == 9
    assert kunado._Bindings.standalone_probe(Binding('dialogue', 'test', {'table': '_nameLang'}))
    assert not kunado._Bindings.standalone_probe(Binding('dialogue', 'test', {'table': '_systemLang'}))
    for other in (replace(item, rules=item.rules[:-1]),
                  replace(item, files=item.files[:1]),
                  replace(item, files=(item.files[0], NativeFile('plugin/addFont.dll', '0' * 64))),
                  replace(item, files=(item.files[0], NativeFile('other.dll', item.files[1].sha256))),
                  replace(item, archive=replace(item.archive, version='2.0.0'))):
        with pytest.raises(GameAssetError, match='compatibility'):
            validate_plan(replace(profile, sources=(other,)))
    with pytest.raises(GameAssetError):
        validate_plan(replace(profile, source_locales=('ja',)))
    with pytest.raises(GameAssetError):
        kunado._Bindings(item.rules).verified_rules([], {})


def test_kunado_wrong_locale_or_competing_input_never_opens_marker(tmp_path):
    paths = {p.casefold(): p for p in (*kunado.INDEXES, kunado.MARKER)}
    archives = [(p, {}, None, False) for p in kunado.INDEXES]
    def run(locale, paths):
        return kunado.discover(tmp_path, paths, archives, Result(), None, None, locale,
                               'pl', 'Synthetic', lambda: None, None, None)
    for locale, issue in [(None, 'source_language'), ('ja', 'language_variant')]:
        result = run(locale, paths)
        assert not result.profile and result.issues[issue]
        assert result.languages == {'en', 'zh-CN', 'zh-TW'}
    for other in ['patch.xp3', 'test.ks', 'lang/other.tjs']:
        assert run('en', {**paths, other: other}).issues['ambiguous']
    assert run('en', {p: p for p in kunado.INDEXES}).issues['ambiguous']


def test_transparent_tlg_probe_changes_only_one_alpha_and_other_codecs_keep_guard():
    assets, formats = providers(('vn_kirikiri',))
    rgba = bytes((20, 33, 190, 0, 0, 0, 0, 0))
    data = encode(Native(2, 1, 1, True, rgba), rgba)
    b = Binding('image', 'vn_kirikiri:tlg5-rgba', {'variant': VARIANT})
    trial = probe(b, data, assets, formats, 'hello')
    trial.verify(trial.modified)
    decoded = assets.decode(b.codec_id, trial.modified, b.config)
    assert decode_png_rgba(decoded.frames[0].png) == (2, 1, rgba[:3] + b'\xff' + rgba[4:])
    with pytest.raises(GameAssetError):
        probe(Binding('image', 'vn_kirikiri:png', {'format':'png'}),
              encode_rgba_png(2, 1, rgba), assets, formats, 'hello')


def test_missing_header_is_only_a_hint(tmp_path):
    (tmp_path / 'data.xp3').write_bytes(bytes(19))
    result = scan(tmp_path, providers)
    assert not result.profile and not result.engine and not result.evidence
    assert result.xp3_notes == {'zero_header'}
    assert result.candidates_engines == ('KiriKiri',)


def test_integrity_note_is_not_a_second_failure(tmp_path):
    (tmp_path / 'data.xp3').write_bytes(fixture(FILES, bad_checksum=True))
    result = scan(tmp_path, providers)
    assert not result.profile and not result.evidence
    assert result.public()['xp3_notes'] == ['integrity']
    assert result.issues['roundtrip'] == 1
    assert result.public()['skipped'] == sum(result.issues.values())
