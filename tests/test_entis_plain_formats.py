# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack

import pytest

from plugins.vn_entis_plain import eri_gamma, noa, xscript
from scriptneko.sdk import FormatError, decode_png_rgba, encode_rgba_png


def test_xscript_changes_only_selected_text_attribute_and_retains_controls():
    raw = (
        '<?xml version="1.0" encoding="utf-8"?>\r\n<xscript>\r\n'
        '  <msg @l="10" char="0" flags="0" index="0" line="10" name_EN="Alice"\r\n'
        '    name_JA="アリス" name_ZHTW="愛麗絲" text_EN="A&#32;line\\nwith&#8;marker"\r\n'
        '    text_JA="日本語" text_ZHTW="文字" timeout="" voices=""/>\r\n'
        '</xscript>\r\n'
    ).encode()
    codec = xscript.StudyXScript()
    en = {'variant': xscript.VARIANT, 'language': 'EN'}
    ja = {'variant': xscript.VARIANT, 'language': 'JA'}
    before = codec.parse(raw, en)
    unit, = before.units
    assert (unit.speaker, unit.source) == ('Alice', f'A line\\nwith{xscript.MARK}marker')
    assert codec.render(before, {}, en) is raw
    with pytest.raises(FormatError, match='inline control'):
        codec.render(before, {unit.key: 'Missing controls'}, en)
    target = f'Cześć\\n"test"{xscript.MARK} koniec'
    output = codec.render(before, {unit.key: target}, en)
    assert codec.parse(output, en).units[0].source == target
    assert codec.parse(output, ja).units == codec.parse(raw, ja).units
    assert b'@l="10"' in output and b'&quot;test&quot;' in output


def test_noa_raw_rebuild_reopens_original_body_and_updated_length():
    payload = b'original'
    name = b'a.eri\0'
    directory_size = 4 + noa.ENTRY.size + 4 + len(name)
    relative = noa.SECTION.size + directory_size
    directory = pack('<I', 1) + noa.ENTRY.pack(len(payload), noa.FILE, 0, relative, 20, 0)
    directory += pack('<I', len(name)) + name
    original = noa.SECTION.pack(b'filedata', len(payload)) + payload
    body = noa.SECTION.pack(b'DirEntry', len(directory)) + directory + original
    raw = noa.HEADER.pack(b'Entis\x1a\0\0', 0x02000400, 0, b'ERISA-Archive file', len(body)) + body
    codec = noa.NoaArchive()
    source = BytesIO(raw)
    idx = codec.inspect(source, noa.CONFIG)
    out = BytesIO()
    codec.rebuild(source, idx, {}, out, noa.CONFIG)
    assert out.getvalue() == raw
    out = BytesIO()
    codec.rebuild(source, idx, {idx.members[0].key: BytesIO(b'changed length')}, out, noa.CONFIG)
    fresh = codec.inspect(out, noa.CONFIG)
    result = BytesIO()
    codec.read_member(out, fresh, fresh.members[0].key, result, noa.CONFIG)
    assert result.getvalue() == b'changed length'
    assert out.getvalue()[64 + relative:len(raw)] == original


def test_eri_gamma_fixed_geometry_and_alpha_with_both_block_directions():
    w, h = 9, 10
    info = eri_gamma.IMAGE.pack(0x20100, 0x03020000, -1, 0x04000001, w, -h, 32, 0, 0, 0, 0, 3, 0, 0, 0)
    hdr = eri_gamma.SECTION.pack(b'FileHdr ', 20) + pack('<5I', 0x20100, 1, 1, 1, 0)
    hdr += eri_gamma.SECTION.pack(b'ImageInf', len(info)) + info
    frame = eri_gamma.SECTION.pack(b'ImageFrm', 5) + b'\1\0\0\0\0'
    body = eri_gamma.SECTION.pack(b'Header  ', len(hdr)) + hdr + eri_gamma.SECTION.pack(b'Stream  ', len(frame)) + frame
    raw = b'Entis\x1a\0\0' + bytes(48) + pack('<Q', len(body)) + body
    geometry = eri_gamma.envelope(raw)
    pixels = bytes((i * 7) & 255 for i in range(w * h * 4))
    native = eri_gamma.encoded_pixels(raw, geometry, pixels)
    codec = eri_gamma.EriLossless()
    doc = codec.decode(native, codec.config)
    assert decode_png_rgba(doc.frames[0].png) == (w, h, pixels)
    assert codec.encode(doc, {}, codec.config) == native
    wanted = b'\xef' + pixels[1:]
    edited = codec.encode(doc, {'image': encode_rgba_png(w, h, wanted)}, codec.config)
    assert decode_png_rgba(codec.decode(edited, codec.config).frames[0].png) == (w, h, wanted)
