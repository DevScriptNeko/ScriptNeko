# SPDX-License-Identifier: GPL-3.0-only
"""Data-only MES fixtures exercise both writers and language selection."""
from dataclasses import replace
from struct import pack

import pytest

from plugins.vn_circus_crx.mes import DAL_SEGNO, NIGHTSHADE, encode
from tests.circus_image_fixtures import crx
from plugins.vn_circus_crx.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import PluginContext
from scriptneko.vn_auto import mes
from scriptneko.vn_auto.scan import scan, validate_plan


def providers(ids):
    assert ids == mes.PLUGIN_IDS
    ctx = PluginContext('vn_circus_crx')
    setup(ctx)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for codec in ctx.archive_codecs.values():
        assets.register_archive_codec(codec)
    for codec in ctx.image_codecs.values():
        assets.register_image_codec(codec)
    for codec in ctx.formats.values():
        formats.register(codec)
    assert not assets.list_profiles()
    return assets, formats


def _script(wire, text, speaker, choice=True):
    name = encode(speaker, replace(wire, whitespace_envelope=False))
    items = bytes([wire.name_opcode]) + name + b'\0'
    items += bytes([wire.line_opcode]) + encode(text, wire) + b'\0'
    if choice:
        items += bytes([wire.line_opcode + 1]) + encode('Yes', wire) + b'\0'
    return pack('<IIH', 1, 3, 7) + wire.signature + items


def _game(root, wire, *, alias=False, choice=True):
    folder = root / 'AdvData'
    (folder / 'MES').mkdir(parents=True)
    (folder / 'GRP').mkdir()
    (folder / 'VOICE.DAT').touch()
    (folder / 'GRP' / 'a.CRX').write_bytes(crx())
    speaker = wire.speaker_symbol if alias else 'Aki'
    english = _script(wire, '@iHello@-', speaker, choice)
    if wire == NIGHTSHADE:
        (folder / 'MES' / 'test_eng.mes').write_bytes(english)
        (folder / 'MES' / 'test.mes').write_bytes(_script(wire, 'こんにちは', speaker, choice))
    else:
        (folder / 'MES' / 'test.mes').write_bytes(english)


@pytest.mark.parametrize('wire,locale,target,expected', [
    (NIGHTSHADE, 'ja', 'en', 'vn_circus_crx:nightshade-mes-choices'),
    (NIGHTSHADE, 'en', 'ja', 'vn_circus_crx:nightshade-mes-choices'),
    (DAL_SEGNO, 'en', 'ja', 'vn_circus_crx:dal-segno-source-ui-and-choices'),
])
def test_mes_data_selects_choices_without_mixing_languages(tmp_path, wire, locale, target, expected):
    _game(tmp_path, wire)
    r = scan(tmp_path, providers, source_locale=locale, target_locale=target)
    assert (r.lines, r.speaker_lines, r.images) == (2, 1, 1)
    assert validate_plan(r.profile) == mes.PLUGIN_IDS
    assert r.profile.source_locales == (locale,)
    source, = [s for s in r.profile.sources if s.name.endswith('.mes')]
    assert source.name.endswith('_eng.mes') == (wire == NIGHTSHADE and locale == 'en')
    assert source.rules[0].codec.codec_id == expected
    assert len(r.evidence) == 2
    assert all(e['original_sha256'] == e['noop_sha256'] != e['edited_sha256'] for e in r.evidence)


@pytest.mark.parametrize('wire,locale', [(NIGHTSHADE, 'ja'), (DAL_SEGNO, 'en')])
def test_mes_cannot_assign_a_name_to_a_dynamic_slot(tmp_path, wire, locale):
    _game(tmp_path, wire, alias=True)
    result = scan(tmp_path, providers, source_locale=locale)
    assert result.profile is None and not result.lines  # alias guard


def test_mes_identical_projection_uses_basic_writer(tmp_path):
    _game(tmp_path, NIGHTSHADE, choice=False)
    result = scan(tmp_path, providers, source_locale='ja')
    assert result.lines == 1
    assert any(s.rules[0].codec.codec_id == 'vn_circus_crx:nightshade-mes' for s in result.profile.sources)


def test_mes_disagreement_between_writers_refuses_file(tmp_path):
    _game(tmp_path, NIGHTSHADE)

    def inconsistent(ids):
        a, f = providers(ids)
        render = f.render

        def changed(doc, translations, config):
            data = render(doc, translations, config)
            if data != doc.raw and doc.format_id.endswith('choices'):
                return doc.raw
            return data

        f.render = changed
        return a, f

    r = scan(tmp_path, inconsistent, source_locale='ja')
    assert r.profile is None and r.issues['ambiguous']


def test_mes_mixed_signatures_and_unpaired_files_remain_closed(tmp_path):
    _game(tmp_path, NIGHTSHADE)
    folder = tmp_path / 'AdvData' / 'MES'
    (folder / 'test_eng.mes').unlink()
    assert scan(tmp_path, providers, source_locale='ja').profile is None
    (folder / 'test_eng.mes').write_bytes(_script(DAL_SEGNO, 'Hello', 'Aki'))
    assert scan(tmp_path, providers, source_locale='en').profile is None


def test_mes_unknown_layout_and_unencodable_locale(tmp_path):
    assert not mes.matches({'advdata/voice.dat', 'data.mes', 'advdata/grp/a.crx'})
    assert not mes.matches({'other/advdata/voice.dat', 'advdata/mes/a.mes', 'advdata/grp/a.crx'})
    assert not mes.candidates('advdata/mes/x.mes', bytes(30), (), formats=None, source_locale='en')
    _game(tmp_path, DAL_SEGNO)
    r = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert r.profile is None and r.issues['encoding']
