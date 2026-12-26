# SPDX-License-Identifier: GPL-3.0-only
"""Pure native-edition routing tests. No game files or installed game profiles."""
import pytest

from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_stock as stock
from scriptneko.vn_auto.scan import Result


def inventory(layout):
    paths = {path.casefold(): path for path in layout}
    rows = [(path, {'size': size}, None, False) for path, (size, _, _) in layout.items()]
    return rows, paths, {path: meta[1] for path, meta in layout.items()}


@pytest.mark.parametrize('which,language', [('chrono', 'en'), ('chrono-zh', 'zh-CN'), ('seven-ja', 'ja'), ('seven-en', 'en')])
def test_stock_edition_language_and_sources(which, language):
    layout = stock._LAYOUTS[which]
    rows, paths, signatures = inventory(layout)
    result = Result()
    assert stock.detect(rows, paths, language, result, signatures) == which
    assert result.languages == ({'en', 'zh-CN'} if which.startswith('chrono') else {'en', 'ja'})
    assert not result.issues
    for path, (_, _, digest) in layout.items():
        stock.validate(which, path, digest)
        with pytest.raises(GameAssetError) as error:
            stock.validate(which, path, '0' * 64)
        assert error.value.code == 'source_changed'
        altered = dict(signatures, **{path: '0' * 64})
        assert stock.detect(rows, paths, language, Result(), altered) == 'refused'
    with pytest.raises(GameAssetError):
        stock.validate(which, 'patch.xp3', next(iter(layout.values()))[2])


@pytest.mark.parametrize('layout', [stock._CHRONO, stock._SEVEN])
@pytest.mark.parametrize('reason', ['language', 'source', 'missing', 'loose', 'extra', 'conflict', 'issue', 'size'])
def test_scope_and_language_refusals(layout, reason):
    rows, paths, signatures = inventory(layout)
    result = Result()
    source = 'en'
    expected = 'ambiguous'
    if reason == 'language':
        source = 'ja' if layout is stock._CHRONO else 'de'
        expected = 'language_variant'
    elif reason == 'source':
        source = None
        expected = 'source_language'
    elif reason == 'missing':
        rows.pop(0)
    elif reason == 'loose':
        paths['new.ks'] = 'New.KS'
    elif reason == 'extra':
        paths['patch.xp3'] = 'patch.xp3'
    elif reason == 'conflict':
        result.conflicts = 1
    elif reason == 'issue':
        result.issues['unsupported'] += 1
    elif reason == 'size':
        rows[0][1]['size'] -= 1
    assert stock.detect(rows, paths, source, result, signatures) == 'refused'
    assert result.issues[expected] == 1


def test_unrelated_archives_cannot_select_stock_readers():
    rows, paths, signatures = inventory(stock._SEVEN)
    assert stock.detect(rows, paths, 'ja', Result(), dict.fromkeys(signatures, '0' * 64)) is None
    assert stock.detect([], {}, None, Result(), {}) is None
    assert not stock.candidate(None, 'data.xp3', 'scenario/test.ks')
    assert not stock.candidate('seven-en', 'patch.xp3', 'scenario/test.ks')
    assert not stock.candidate('chrono', 'Data.xp3', 'face.png')
    assert not stock.binding('chrono', 'Data.xp3', 'scenario/test.ks', b'')
    assert not stock.binding('chrono', 'Data.xp3', 'macro/systemstring.tjs', b'')
    assert not stock.binding('seven-ja', 'data.xp3', 'scenario/startscenario.ks', b'')
    assert not stock.binding('seven-en', 'data.xp3', 'another.psd', b'')


def test_seven_days_isolates_language_branches_and_layered_images():
    assert len(stock._STORIES) == 38
    assert len(stock._LAYER_FILES) == 5
    jp = set()
    for path in stock._STORIES:
        en = stock.binding('seven-en', 'data.xp3', path, b'')
        ja = stock.binding('seven-ja', 'data.xp3', path, b'')
        assert en.kind == ja.kind == 'dialogue'
        assert en.codec_id in stock.EN_IDS and en.codec_id not in stock.JA_IDS
        assert ja.codec_id in stock.JA_IDS and ja.codec_id not in stock.EN_IDS
        jp.add(ja.codec_id)
    assert jp == stock.JA_IDS
    for path in stock._LAYER_FILES:
        image = stock.binding('seven-ja', 'data.xp3', path, b'')
        assert image == stock.binding('seven-en', 'data.xp3', path, b'')
        assert image.kind == 'image' and image.codec_id in stock.IMAGE_IDS


def test_chrono_selects_scoped_role_and_interface_readers():
    selected = (stock._ADJ | stock._UI_ADJ | stock._EXTRA_ADJ | stock._EXTRA_ANON
                | {'main/about.ks', 'scenario/3-1.ks', 'scenario/prologue.ks'})
    assert len(selected) == 47
    bindings = [stock.binding('chrono', 'Data.xp3', path, b'') for path in selected]
    assert all(b.kind == 'dialogue' and b.config['encoding'] == 'utf-16-le' for b in bindings)
    assert {b.codec_id for b in bindings} == stock.CHRONO_IDS
    assert not stock.binding('chrono', 'face.xp3', 'main/about.ks', b'')
    assert not stock.binding('chrono', 'Data.xp3', 'system/Menus.tjs', b'')


@pytest.mark.parametrize('path,variant', [
    ('gsys/macro.ks', 'speaker-captions'),
    ('gsys/SystemConfig.tjs', 'seven-days-en-dynamic-config-ui-v1'),
    ('gsys/scn/ExtHistoryLayer.ks', 'history-close-hint'),
])
def test_seven_ui_is_an_exact_independent_english_field_set(path, variant):
    reader = stock.binding('seven-en', 'data.xp3', path, b'')
    assert reader.kind == 'dialogue' and reader.codec_id in stock.SEVEN_EN_IDS
    assert reader.config == {'variant': variant}
    assert not stock.binding('seven-ja', 'data.xp3', path, b'')
    assert not stock.binding('seven-en', 'data.xp3', 'copy/' + path, b'')
    assert not stock.binding('seven-en', 'data.xp3', 'gsys/first.ks', b'')
    assert not stock.binding('seven-en', 'data.xp3', 'system/MainWindow.tjs', b'')
