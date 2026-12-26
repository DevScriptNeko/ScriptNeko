# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO

from PIL import Image
import pytest

from scriptneko.game_assets.raster import _png_chunks, _png_rebuild
from scriptneko.vn_auto.scan import scan, validate_plan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers
from tools import xp3_trial

_STORY = '*start\r\n春の夜です。[p]\r\n'.encode('cp932')


def _raster(fmt, **kwargs):
    output = BytesIO()
    with Image.new('RGB', (12, 8), (82, 19, 100)) as canvas:
        canvas.save(output, format=fmt, **kwargs)
    return output.getvalue()


@pytest.mark.parametrize('target', ['tr', 'pl'])
def test_separate_native_trial_of_legacy_text_and_art(tmp_path, target):
    raw = fixture([('story.ks', [(1, _STORY)]), ('album/x.JPG', [(0, _raster('JPEG'))]),
                   ('album/f.bmp', [(1, _raster('BMP'))]), ('ignored.jpg', [(0, b'not actually an image')])])
    game = tmp_path / 'game'
    game.mkdir()
    work = tmp_path / 'scratch'
    work.mkdir()
    (game / 'story.xp3').write_bytes(raw)
    result = scan(game, providers, target_locale=target)
    assert not result.profile and result.issues['encoding']
    result = scan(game, providers, target_locale=target, kag_unicode=True)
    assert result.profile and validate_plan(result.profile)
    assert 'UTF-16LE' in result.profile.description
    assert (result.lines, result.images) == (1, 2)
    assert result.issues['unsupported'] == 1
    entry, = result.evidence
    assert entry['trials'] == 3 and entry['original_sha256'] == entry['noop_sha256'] != entry['edited_sha256']
    trial = xp3_trial.run(game, work, 'ja', target, kag_unicode=True)
    assert trial['plan'] and trial['summary']['images'] == 2 and not trial['runtime_tested']
    assert (game / 'story.xp3').read_bytes() == raw and not list(work.iterdir())


def test_unicode_rescan_keeps_line_controls_outside_the_project(tmp_path):
    text = '*start\r\n\\\r\n今日は晴れ。[p]\\\r\n'
    archive = tmp_path / 'data.xp3'
    archive.write_bytes(fixture([('scene.ks', [(1, text.encode('cp932'))])]))
    result = scan(tmp_path, providers, target_locale='pl', kag_unicode=True)
    assert result.profile and result.lines == 1
    ref = result.profile.sources[0].rules[0].codec
    _, formats = providers(('vn_kirikiri',))
    src = formats.parse(ref.codec_id, text.encode('cp932'), ref.config)
    updated = formats.render(src, {src.units[0].key: 'Żółć'}, ref.config)
    assert updated.decode('utf-16') == text.replace('今日は晴れ。', 'Żółć')
    archive.write_bytes(fixture([('scene.ks', [(1, updated)])]))
    again = scan(tmp_path, providers, target_locale='tr')
    assert again.profile and again.lines == 1 and 'kag_unicode' not in again.public()


def test_native_png_does_not_accumulate_duplicate_metadata():
    source = _raster('PNG', icc_profile=b'original test bytes')
    result = source
    for _ in range(2):
        with Image.new('RGBA', (12, 8), (7, 85, 15, 255)) as canvas:
            canvas.info['icc_profile'] = b'other metadata'
            result = _png_rebuild(result, image=canvas)
        def profiles(raw):
            return [v for k, v, _ in _png_chunks(raw)[3] if k == b'iCCP']
        assert len(profiles(result)) == 1 and profiles(result) == profiles(source)


def test_paired_occurrences_do_not_degrade_to_ordinary_text(tmp_path):
    text = '*start\r\n[wrap text="今日は"]今日は [wrap text="晴れ"]晴れ[p]\r\n'
    archive = tmp_path / 'data.xp3'
    archive.write_bytes(fixture([('scene.ks', [(1, text.encode('cp932'))])]))
    result = scan(tmp_path, providers, target_locale='pl', kag_unicode=True)
    assert result.profile and result.lines == 1
    codec = result.profile.sources[0].rules[0].codec
    assert codec.config['dialect'] == 'wrap'
    _, formats = providers(('vn_kirikiri',))
    src = formats.parse(codec.codec_id, text.encode('cp932'), codec.config)
    updated = formats.render(src, {src.units[0].key: 'Żółć ışık'}, codec.config)
    assert updated.startswith(b'\xff\xfe')
    assert '[wrap text="Żółć"]Żółć [wrap text="ışık"]ışık' in updated.decode('utf-16')
    archive.write_bytes(fixture([('scene.ks', [(1, updated)])]))
    again = scan(tmp_path, providers, target_locale='tr')
    assert again.profile and again.lines == 1
    bad = text.replace('今日は"]', '今夜"]')
    archive.write_bytes(fixture([('scene.ks', [(1, bad.encode('cp932'))])]))
    assert not scan(tmp_path, providers, kag_unicode=True).profile


@pytest.mark.parametrize('body', [b'Hello[p]', '猫[p]'.encode('utf-8'), b'\xff\xfe\x00\x00A\x00\x00\x00'])
def test_unicode_opt_in_is_not_a_fallback_encoding(tmp_path, body):
    (tmp_path / 'data.xp3').write_bytes(fixture([('scene.ks', [(1, body)])]))
    assert not scan(tmp_path, providers, target_locale='pl', kag_unicode=True).profile
