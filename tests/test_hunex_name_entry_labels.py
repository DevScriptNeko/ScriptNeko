"""Owned input tables verify prompt edits cannot alter functional glyph grids."""
from struct import pack, pack_into, unpack_from
import pytest
from plugins.vn_hunex_pc.dialogue import envelope, split
from plugins.vn_hunex_pc.ui_name_labels import HeseNameEntryLabels, VARIANT
from scriptneko.sdk import FormatError

CONFIG = {'variant': VARIANT}


def fixture():
    chars = 'ABcdef >'
    csb = b'CSB\0\0\0\1\0' + pack('<I', len(chars)) + bytes(20)
    csb += b''.join(c.encode() + bytes(6-len(c.encode())) for c in chars)
    base = (64 + 4*106 + 31) & ~31
    native = bytearray(base)
    native[:8] = b'HESE\0\0\1\0'
    pack_into('<II', native, 8, base, 106)
    for ordinal in range(106):
        pack_into('<I', native, 64+4*ordinal, len(native)-base)
        native.extend(pack('<4H', 0x8000, 0x8001, 0x8002, 0))
    native.extend(bytes(-len(native) % 32))
    return envelope(csb) + bytes(native)


def test_six_prompts_grow_but_all_keyboard_cells_and_payloads_stay_exact():
    raw = fixture(); codec = HeseNameEntryLabels()
    doc = codec.parse(raw, CONFIG)
    assert len(doc.units) == 6
    assert codec.render(doc, {}, CONFIG) == raw
    targets = {u.key: u.source+' def' for u in doc.units}
    out = codec.render(doc, targets, CONFIG)
    assert {u.key: u.source for u in codec.parse(out, CONFIG).units} == targets
    _, old, _ = split(raw); _, new, _ = split(out)
    assert new[64+6*4:len(old)] == old[64+6*4:]
    for ordinal in range(6, 106):
        assert unpack_from('<I', new, 64+4*ordinal) == unpack_from('<I', old, 64+4*ordinal)


def test_keyboard_unit_is_not_exposed_and_cannot_be_edited():
    codec = HeseNameEntryLabels(); doc = codec.parse(fixture(), CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {'ui-0006-run-000': 'def'}, CONFIG)


def test_wrong_table_role_rejected():
    raw = fixture(); prefix, native, _ = split(raw); native = bytearray(native)
    pack_into('<I', native, 12, 105)
    with pytest.raises(FormatError):
        HeseNameEntryLabels().parse(prefix+bytes(native), CONFIG)
