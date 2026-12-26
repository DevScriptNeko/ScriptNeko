# SPDX-License-Identifier: GPL-3.0-only
"""Small, synthetic Kunado archives exercising reopen and exact undo."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import kunado_revision as rev
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from plugins.vn_kirikiri.kunado_named_display import NativeDisplayNamePackage
from plugins.vn_kirikiri.kunado_package import KunadoEnglishPackage
from scriptneko.sdk import GameAssetError, NativePackageContext
from scriptneko.vn_auto import kirikiri, kunado
from scriptneko.vn_auto.scan import _plan, validate_plan
from tests.test_rewrite_xp3 import fixture


DATA, MARKER = kunado.DATA, kunado.MARKER
EN = b'tf.nowMessageLang="a"; tf.langScenario=%["k"=>"One"];'
CN = b'tf.nowMessageLang="a"; tf.langScenario=%["k"=>"Two"];'
TAG = b'synthetic marker only'
CTX = NativePackageContext('en', 'pl')
CONFIG = dict(kunado.package('en', digest='c'*64).archive.config)


def _inputs(data, marker=TAG):
    return {DATA: BytesIO(data), MARKER: BytesIO(marker)}


def _raw_edit(stock, changes):
    codec = XP3ArchiveCodec()
    source, output = BytesIO(stock), BytesIO()
    index = codec.inspect(source, rev.NATIVE)
    codec.rebuild(source, index, {index.members[i].key: BytesIO(v) for i, v in changes.items()}, output, rev.NATIVE)
    return output.getvalue()


@pytest.fixture
def stock(monkeypatch):
    raw = fixture([('lang/lang_en/a_lang.tjs', [(1, EN)]),
                   ('lang/lang_zhcn/a_lang.tjs', [(1, CN)]),
                   ('hidden.ks', [(1, b'opaque')])], zipped_index=True)
    state = XP3ArchiveCodec().inspect(BytesIO(raw), rev.NATIVE).state
    monkeypatch.setattr(rev, 'SIZE', len(raw))
    monkeypatch.setattr(rev, 'POINTER', state.index_offset)
    monkeypatch.setattr(rev, 'DIGEST', sha256(raw).hexdigest())
    monkeypatch.setattr(rev, 'SIGNATURE', state.signature.hex())
    monkeypatch.setattr(rev, 'MARKER', (len(TAG), sha256(TAG).digest()))
    return raw


def _package_edit(raw, changes):
    codec = NativeDisplayNamePackage()
    sources, outputs = _inputs(raw), _inputs(b'', b'')
    index = codec.inspect(sources, CONFIG, context=CTX)
    codec.rebuild(sources, index, {index.members[i].key: BytesIO(v) for i, v in changes.items()},
                  outputs, CONFIG, context=CTX)
    assert outputs[MARKER].getvalue() == TAG and sources[DATA].getvalue() == raw
    return outputs[DATA].getvalue()


@pytest.mark.parametrize('lang', kunado.LOCALES)
@pytest.mark.parametrize('picker', [True, False])
def test_local_source_plan_is_distinct_and_pinned(lang, picker):
    original = kunado.package(lang, shared_picker=picker)
    local = kunado.package(lang, shared_picker=picker, digest='a'*64)
    assert local.rules == original.rules and local.files[1] == original.files[1]
    assert local.files[0].sha256 == 'a'*64
    assert kunado.locale_for((local,)) == lang
    plan = _plan(kirikiri, (local,), 'Stock')
    assert validate_plan(plan) == kirikiri.PLUGIN_IDS
    assert 'Edited Kunado archive' in plan.description
    assert ('picker labels are shared' in plan.description) == picker
    assert 'Edited Kunado archive' not in _plan(kirikiri, (original,), 'Stock').description
    assert plan.profile_id != _plan(kirikiri, (original,), 'Stock').profile_id
    for invalid in [replace(local, files=original.files), replace(local, archive=original.archive),
                    replace(local, files=(*local.files[:1], replace(local.files[1], sha256='d'*64))),
                    replace(local, rules=local.rules[:-1]),
                    replace(local, files=(replace(local.files[0], sha256='e'*64), local.files[1]))]:
        with pytest.raises(GameAssetError):
            kunado.locale_for((invalid,))


def test_restore_slot_and_flatten_older_change(stock):
    en, cn = EN.replace(b'One', b'Edited'), CN.replace(b'Two', b'Changed')
    first = _raw_edit(stock, {0: en, 1: cn})
    second = _package_edit(first, {0: EN})
    assert _package_edit(first, {}) == _package_edit(first, {0: en}) == first
    assert second == _raw_edit(stock, {1: cn})
    assert _package_edit(second, {0: en}) == first
    with pytest.raises(GameAssetError):
        _package_edit(first, {1: CN})
    assert _package_edit(_raw_edit(stock, {0: en}), {0: EN}) == stock
    assert _package_edit(stock, {}) == stock


def test_rebuild_active_slot_rejects_noncanonical_edits(stock):
    first = _raw_edit(stock, {0: EN.replace(b'One', b'Edited')})
    for key, raw in [(2, b'html'), (0, EN + b'//new'), (0, EN.replace(b'"k"', b'"h"')),
                     (0, EN.replace(b'One', b'Two%')), (0, EN.replace(b'One', b'Two\\x'))]:
        with pytest.raises(GameAssetError):
            _package_edit(first, {key: raw})


def test_reject_opaque_substitution_wrong_marker_and_trailing_or_double_append(stock):
    first = _raw_edit(stock, {0: EN.replace(b'One', b'Three')})
    def flip(n):
        return first[:n] + bytes([first[n] ^ 1]) + first[n+1:]
    invalid = [flip(19), flip(len(stock)), first + b'\0',
               _raw_edit(first, {0: EN.replace(b'One', b'Four')}),
               _raw_edit(stock, {2: b'other'}),
               _raw_edit(stock, {1: CN + b' // comment'}),
               _raw_edit(stock, {1: CN.replace(b'Two', b'Two\\x')})]
    for content in invalid:
        with pytest.raises(GameAssetError):
            NativeDisplayNamePackage().inspect(_inputs(content), CONFIG, context=CTX)
    with pytest.raises(GameAssetError):
        NativeDisplayNamePackage().inspect(_inputs(first, b'bad marker'), CONFIG, context=CTX)


def test_refuse_arbitrary_revision_keys():
    for value in (True, 'a'*64, '', kunado.REVISION + ':' + kunado.FILES[0].sha256):
        with pytest.raises(GameAssetError):
            NativeDisplayNamePackage.validate_config(dict(CONFIG, revision=value))
    with pytest.raises(GameAssetError):
        NativeDisplayNamePackage.validate_config(dict(CONFIG, archive_file='other.xp3'))
    with pytest.raises(GameAssetError):
        KunadoEnglishPackage.validate_config(CONFIG)
