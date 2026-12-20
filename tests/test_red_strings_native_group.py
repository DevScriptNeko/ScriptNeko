# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
import pytest
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext
from plugins.vn_gamemaker_red_strings.native_literal_views import NativeUteLiterals, NativeTableLiterals, NativeLinkedTableLiterals
from plugins.vn_gamemaker_red_strings.native_text_group import NativeTextGroup, VARIANT
from plugins.vn_gamemaker_red_strings.scene_table import header
from test_red_strings_preformat import markers


def config(codec):
    return {'variant': codec.variant}


def sources():
    result = {'lang_en.ini': b'%ROW%\tHello %OTHER% world.\r\n', 'lang_extra_en.ini': b'%OTHER%\tNative text\n'}
    for i in range(118):
        name = f'Club/owned{i:03d}.ute'
        result[name] = b'\xef\xbb\xbf[VAR:NF_A]%ROW%' if i == 0 else b'%OTHER%'
        if i < 100:
            cached = f'text_en/{name}.preformat'
            result[cached] = b'[SETMARKER:start][NAME:Native actor]Text %OTHER% tail.[CLEAR][SETMARKER:end]'
            result[cached.removesuffix('.preformat') + '_markers.ini'] = markers(result[cached])
    return {n: BytesIO(r) for n, r in result.items()}


def test_raw_bom_table_literal_runs_and_immutable_linked_authors():
    raw = b'\xef\xbb\xbf[NAME:Native actor]Hello %KEY% friend.//keep\r\n'
    c = NativeUteLiterals(); d = c.parse(raw, config(c))
    assert [u.speaker for u in d.units] == ['Native actor'] * 2
    changed = c.render(d, {d.units[0].key: 'Longer translated prose'}, config(c))
    assert changed.startswith(b'\xef\xbb\xbf') and b'%KEY%' in changed and b'//keep\r\n' in changed
    table = NativeLinkedTableLiterals(); raw = header({'A': 'NativeActor'}) + b'%A%\tText & more %REF% end\r\n%B%\t[ID:X]\n'
    doc = table.parse(raw, config(table))
    assert len(doc.units) == 3 and {u.speaker for u in doc.units} == {'NativeActor'}
    assert table.render(doc, {}, config(table)) == raw
    for bad in ('new\tcolumn', 'new%REF%', 'new//comment'):
        with pytest.raises(FormatError): table.render(doc, {doc.units[0].key: bad}, config(table))
    forged = replace(doc, units=(replace(doc.units[0], speaker='Other'), *doc.units[1:]))
    with pytest.raises(FormatError): table.render(forged, {}, config(table))
    with pytest.raises(FormatError): NativeTableLiterals().parse(b'%A%\tX\n%A%\tY', config(NativeTableLiterals()))


def test_group_mixed_batch_order_noop_growth_fresh_and_negative_closure():
    c = NativeTextGroup(); cfg = {'variant': VARIANT, 'source_locale': 'en'}; ctx = NativePackageContext('en', 'pl')
    src = sources(); index = c.inspect(src, cfg, context=ctx)
    assert len(index.members) == 102
    captures = {}; order = []
    @contextmanager
    def opening(key):
        order.append(key); output = BytesIO(); yield output; captures[key] = output.getvalue()
    keys = (index.members[-1].key, index.members[0].key, index.members[4].key)
    c.read_members(src, index, keys, opening, cfg, context=ctx)
    assert order == list(keys)
    out = {n: BytesIO() for n in src}; c.rebuild(src, index, {}, out, cfg, context=ctx)
    assert {n: s.getvalue() for n, s in out.items()} == {n: s.getvalue() for n, s in src.items()}
    name = 'lang_en.ini'; view = BytesIO(); c.read_member(src, index, name, view, cfg, context=ctx)
    fmt = NativeLinkedTableLiterals(); doc = fmt.parse(view.getvalue(), config(fmt))
    assert {u.speaker for u in doc.units} == {'A'}
    replacement = fmt.render(doc, {u.key: u.source + ' longer' for u in doc.units}, config(fmt))
    out = {n: BytesIO() for n in src}; c.rebuild(src, index, {name: BytesIO(replacement)}, out, cfg, context=ctx)
    fresh = c.inspect(out, cfg, context=ctx); view = BytesIO(); c.read_member(out, fresh, name, view, cfg, context=ctx)
    assert view.getvalue() == replacement
    assert out['Club/owned000.ute'].getvalue() == src['Club/owned000.ute'].getvalue()
    bad = dict(src); bad.pop('Club/owned117.ute')
    with pytest.raises(GameAssetError): c.inspect(bad, cfg, context=ctx)
    bad = dict(src); bad['Club/owned117.ute'] = bad['Club/owned116.ute']
    with pytest.raises(GameAssetError): c.inspect(bad, cfg, context=ctx)
    with pytest.raises(GameAssetError): c.inspect(src, cfg, context=NativePackageContext('ja', 'pl'))
    with pytest.raises(GameAssetError): c.rebuild(src, index, {name: BytesIO(replacement.replace(b'%OTHER%', b'%WRONG%'))}, {n: BytesIO() for n in src}, cfg, context=ctx)
    @contextmanager
    def mutating(key):
        object.__setattr__(index.members[0], 'name', 'forged.ute')
        yield BytesIO()
    with pytest.raises(GameAssetError): c.read_members(src, index, keys, mutating, cfg, context=ctx)
