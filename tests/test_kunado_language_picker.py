# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic captions and XP3 members. No game files or downloads required."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import kunado_language_picker as picker
from plugins.vn_kirikiri.kunado_chinese_text import ChineseDisplayTable
from plugins.vn_kirikiri.kunado_display_tables import DisplayTable
from plugins.vn_kirikiri.kunado_named_display import NativeDisplayNamePackage
from plugins.vn_kirikiri.kunado_package import KunadoEnglishPackage
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext
from scriptneko.vn_auto import kirikiri, kunado
from scriptneko.vn_auto.scan import _TRIAL_TEXT, _plan, validate_plan
from tests.test_rewrite_xp3 import fixture


CFG = {'table': picker.TABLE}
CODEC = DisplayTable()


@pytest.fixture
def owned(monkeypatch):
    def make(empty=False):
        rows = ['; synthetic'] * 1444
        for key, _, positions in picker._FIELDS:
            for n in positions:
                label = '' if empty else ('Confirm' if key == 'picker-confirm' else key)
                rows[n-1] = f'test_{n}("{label}");'
        return b'\xff\xfe' + ('\r\n'.join(rows)+'\r\n').encode('utf-16-le')
    monkeypatch.setattr(picker, '_MASKED', sha256(make(True)).hexdigest())
    return make()


def test_linked_captions_and_explicit_slots(owned):
    doc = CODEC.parse(owned, CFG)
    assert [u.key for u in doc.units] == [
        'picker-heading', 'picker-confirm', 'picker-en', 'picker-zh-TW', 'picker-zh-CN']
    assert all(u.speaker is None for u in doc.units)
    assert CODEC.render(doc, {u.key: u.source for u in doc.units}, CFG) == owned
    after = CODEC.render(doc, {'picker-zh-TW': '測試'}, CFG)
    assert after == owned.replace('picker-zh-TW'.encode('utf-16-le'), '測試'.encode('utf-16-le'))
    assert after.count('測試'.encode('utf-16-le')) == 2
    assert CODEC.parse(after, CFG).units[3].source == '測試'
    for text in set(_TRIAL_TEXT.values()):
        edited = CODEC.render(doc, {'picker-heading': text}, CFG)
        assert CODEC.parse(edited, CFG).units[0].source == text


@pytest.mark.parametrize('bad', [
    '', ' unsafe', 'trailing ', '"', 'ab\\', 'x\nz', 'x\tz', 'a;b', 'a%1', 'a&x', 'a[b]',
    'a\u202eb', 'a\u2028b', 'X'*25, 'PICKER-ZH-TW', '\ud800', 3, None,
])
def test_control_injection_and_ambiguous_names(owned, bad):
    doc = CODEC.parse(owned, CFG)
    with pytest.raises(FormatError):
        CODEC.render(doc, {'picker-en': bad}, CFG)


def test_wrong_shape_cannot_be_edited(owned):
    for broken in (owned[2:], owned[:-1], owned+b'\x00\x00', owned.replace(b';', b'!', 1),
                   owned.replace('picker-en'.encode('utf-16-le'), 'Different'.encode('utf-16-le'), 1)):
        with pytest.raises(FormatError):
            CODEC.parse(broken, CFG)
    doc = CODEC.parse(owned, CFG)
    with pytest.raises(FormatError):
        CODEC.render(doc, {'picker-ja': 'Unused'}, CFG)
    with pytest.raises(FormatError):
        CODEC.render(replace(doc, units=doc.units[1:]), {}, CFG)
    with pytest.raises(FormatError):
        CODEC.render(replace(doc, state=b'other'), {}, CFG)
    with pytest.raises(FormatError):
        ChineseDisplayTable.validate_config(CFG)


@pytest.mark.parametrize('lang', ['en', 'zh-CN', 'zh-TW'])
def test_private_plan_is_explicit_and_backward_compatible(lang):
    old = kunado.package(lang)
    enabled = kunado.package(lang, shared_picker=True)
    assert old == kunado.package(lang, shared_picker=False)
    assert len(old.rules) == 9 and old.rules == enabled.rules[:-1]
    assert enabled.archive.config['variant'] == picker.VARIANT
    assert old.archive.config['variant'] == 'kunado-en-unprotected-xp3-v1'
    assert enabled.rules[-1].pattern == picker.PATH and enabled.rules[-1].codec.config == CFG
    assert enabled.files == old.files
    before, after = (_plan(kirikiri, (p,), 'Test') for p in (old, enabled))
    assert before.profile_id != after.profile_id
    assert before.source_locales == after.source_locales == (lang,)
    assert validate_plan(before) == validate_plan(after) == kirikiri.PLUGIN_IDS
    for invalid in (replace(enabled, rules=old.rules), replace(old, rules=enabled.rules)):
        with pytest.raises(GameAssetError):
            kunado.locale_for((invalid,))
    with pytest.raises(ValueError):
        kunado.package(lang, shared_picker=1)


def test_opt_in_gate_and_fresh_native_rebuild(owned):
    raw = fixture([('lang/lang_en/test.tjs', [(1, b'owned')]), (picker.PATH, [(1, owned)])],
                  zipped_index=True)
    marker = b'test marker'
    sources = {kunado.DATA: BytesIO(raw), kunado.MARKER: BytesIO(marker)}
    ctx = NativePackageContext('en', 'pl')
    codec = NativeDisplayNamePackage()
    old = kunado.package('en').archive.config
    enabled = kunado.package('en', shared_picker=True).archive.config
    with pytest.raises(GameAssetError):
        KunadoEnglishPackage.validate_config(enabled)
    with pytest.raises(GameAssetError):
        codec.validate_config(dict(enabled, marker_file='plugin/other.dll'))
    old_idx = codec.inspect(sources, old, context=ctx)
    idx = codec.inspect(sources, enabled, context=ctx)
    key = next(m.key for m in idx.members if m.name == picker.PATH)
    expected = CODEC.render(CODEC.parse(owned, CFG), {'picker-en': 'Test'}, CFG)

    def rebuild(snapshot, config, candidate):
        targets = {p: BytesIO() for p in sources}
        codec.rebuild(sources, snapshot, {key: BytesIO(candidate)}, targets, config, context=ctx)
        return targets

    with pytest.raises(GameAssetError):
        rebuild(old_idx, old, expected)
    with pytest.raises(GameAssetError):
        rebuild(old_idx, enabled, expected)
    with pytest.raises(GameAssetError):
        rebuild(idx, enabled, expected.replace(b';', b'!', 1))
    output = rebuild(idx, enabled, expected)
    assert output[kunado.MARKER].getvalue() == marker
    fresh = NativeDisplayNamePackage()
    rebuilt = fresh.inspect(output, enabled, context=ctx)
    received = BytesIO()
    fresh.read_member(output, rebuilt, key, received, enabled, context=ctx)
    assert received.getvalue() == expected
    assert sources[kunado.DATA].getvalue() == raw
