"""Owned UI bodies: native formatting/opaque fields remain immutable."""
from struct import pack
from dataclasses import replace
import pytest
from plugins.vn_unity_container.unbound_initial_ui import UnboundInitialUi, VARIANT
from scriptneko.sdk import FormatError

CONFIG={'variant':VARIANT}


def string(value):
    raw=value.encode('utf8')
    return pack('<i',len(raw))+raw+bytes((-len(raw))%4)


def fixture(script):
    header=bytes(12)+pack('<Iiq',1,1,script)+string('Owned')
    graphic=bytes(12)+pack('<4f',1,1,1,1)+pack('<I',1)+bytes(16)+pack('<II',1,0)
    font=bytes(56)if script==932 else b''
    tail=b''if script==932 else bytes(408)
    return header+graphic+font+string('  Owned <b>label</b>\nNext  ')+tail


@pytest.mark.parametrize('script',[932,2386,1484])
def test_native_label_edit_preserves_controls_and_opaque_suffix(script):
    raw=fixture(script);codec=UnboundInitialUi();document=codec.parse(raw,CONFIG)
    assert codec.render(document,{},CONFIG)==raw
    changes={unit.key:unit.source+' changed'for unit in document.units}
    result=codec.render(document,changes,CONFIG)
    fresh=codec.parse(result,CONFIG)
    assert [(u.key,u.source)for u in fresh.units]==[(u.key,changes[u.key])for u in document.units]
    assert b'<b>'in result and b'</b>'in result
    if script!=932:assert result[-408:]==bytes(408)


def test_changed_opaque_metadata_is_not_a_valid_old_snapshot():
    codec=UnboundInitialUi();document=codec.parse(fixture(2386),CONFIG)
    altered=replace(document,raw=document.raw[:-1]+b'\x01')
    with pytest.raises(FormatError):codec.render(altered,{},CONFIG)


def test_unsafe_literal_and_foreign_script_are_rejected():
    codec=UnboundInitialUi();document=codec.parse(fixture(932),CONFIG)
    with pytest.raises(FormatError):codec.render(document,{document.units[0].key:'[call]'},CONFIG)
    with pytest.raises(FormatError):codec.parse(fixture(9999),CONFIG)
