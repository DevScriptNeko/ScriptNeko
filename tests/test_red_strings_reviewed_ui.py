# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import pytest
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_gamemaker_red_strings import native_reviewed_ui_archive as module
from plugins.vn_gamemaker_red_strings._native_txtr.strg_growth import strings
from test_red_strings_caption_growth import fixture


def configured(monkeypatch):
    raw, scope = fixture()
    monkeypatch.setattr(module, '_CAPTION_SCOPE', scope)
    monkeypatch.setattr(module, '_FIELDS', {3: {'id':3, 'format':'display', 'role':'ini_human_default'}})
    frozen=sha256()
    for identity,value in enumerate((b'prototype',b'shaker',b'caption')):
        frozen.update(struct.pack('<II',identity,len(value)));frozen.update(value)
    monkeypatch.setattr(module, '_SCOPE', {'frozen_control_sha256': {'1':sha256(b'shaker').hexdigest()},
                                         'frozen_unselected_values_sha256':frozen.hexdigest()})
    codec = module.NativeReviewedUiAndAtlasArchive(); config = {'variant':module.VARIANT}
    return raw, scope, codec, config


def test_combined_ui_caption_and_image_order_fresh_noop_and_repeated_edit(monkeypatch):
    raw, scope, codec, cfg = configured(monkeypatch); source=BytesIO(raw)
    index=codec.inspect(source,cfg); captured={}; order=[]
    @contextmanager
    def opening(key):
        order.append(key); out=BytesIO(); yield out; captured[key]=out.getvalue()
    keys=(module.CAPTION,'texture-1','string-3','texture-0')
    codec.read_members(source,index,keys,opening,cfg); assert order==list(keys)
    noop=BytesIO();codec.rebuild(source,index,{},noop,cfg);assert noop.getvalue()==raw
    w,h,pixels=decode_png_rgba(captured['texture-0'])
    image=encode_rgba_png(w,h,bytes((91,27,13,127))*(w*h))
    targets={'string-3':BytesIO(b'An owned displayed field'),module.CAPTION:BytesIO(b'Owned translated shaker'),'texture-0':BytesIO(image)}
    output=BytesIO();codec.rebuild(source,index,targets,output,cfg)
    fresh_source=BytesIO(output.getvalue());fresh=codec.inspect(fresh_source,cfg)
    captured.clear();order.clear();codec.read_members(fresh_source,fresh,keys,opening,cfg)
    assert order==list(keys) and captured['string-3']==b'An owned displayed field'
    assert captured[module.CAPTION]==b'Owned translated shaker'
    assert decode_png_rgba(captured['texture-0'])==(w,h,bytes((91,27,13,127))*(w*h))
    from plugins.vn_gamemaker_red_strings.caption_growth import guard
    assert guard(output.getvalue(),scope)[1][1][1]==b'shaker'
    assert len(guard(output.getvalue(),scope)[1])==5
    again=BytesIO();codec.rebuild(fresh_source,fresh,{module.CAPTION:BytesIO(b'Another caption')},again,cfg)
    assert len(guard(again.getvalue(),scope)[1])==5
    assert source.getvalue()==raw


def test_control_lookup_and_mutable_snapshot_fail_closed(monkeypatch):
    raw, scope, codec, cfg = configured(monkeypatch); source=BytesIO(raw);index=codec.inspect(source,cfg)
    with pytest.raises(GameAssetError):
        codec.rebuild(source,index,{'string-3':BytesIO(b'%NEW_KEY%')},BytesIO(),cfg)
    bad=bytearray(raw);bad[scope.operand_offset-1]^=1
    with pytest.raises(GameAssetError):codec.inspect(BytesIO(bad),cfg)
    @contextmanager
    def opening(_):
        yield BytesIO();cfg['variant']='changed'
    with pytest.raises(GameAssetError):codec.read_members(source,index,('string-3',),opening,cfg)


def test_reviewed_numeric_scope_is_bounded_and_canonical_hash_pinned(tmp_path, monkeypatch):
    original=Path(module.__file__).with_name('reviewed_ui_scope.json').read_bytes().replace(b'\r\n',b'\n')
    monkeypatch.setattr(module,'__file__',str(tmp_path/'native_reviewed_ui_archive.py'))
    path=tmp_path/'reviewed_ui_scope.json'
    path.write_bytes(original);assert len(module.reviewed_scope()['fields'])==151
    path.write_bytes(original.replace(b'\n',b'\r\n'));assert len(module.reviewed_scope()['fields'])==151
    path.write_bytes(original.replace(b'151',b'152',1)+b' ')
    with pytest.raises(GameAssetError):module.reviewed_scope()
    path.write_bytes(b' ' * 32769)
    with pytest.raises(GameAssetError):module.reviewed_scope()
