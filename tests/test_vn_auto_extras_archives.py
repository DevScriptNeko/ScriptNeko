# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic native inputs, no installation assets or game profiles."""
from io import BytesIO
from struct import pack

import pytest

from plugins.vn_artemis_pf6_plain import plugin as artemis
from plugins.vn_bgi import plugin as bgi
from plugins.vn_entis_plain import eri_gamma, noa, plugin as entis
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import PluginContext, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import extras_artemis, extras_bgi, extras_entis
from scriptneko.vn_auto.scan import scan, validate_plan
from tests.test_rewrite_bgi_cbg1 import own_archive, own_image
from tests.test_rewrite_bgi_dsc import fixture as dsc_fixture
from tests.test_rewrite_bgi_scenario import fixture as scenario


def providers(ids):
    plugin_id, = ids
    ctx = PluginContext(plugin_id)
    {'vn_bgi': bgi, 'vn_entis_plain': entis, 'vn_artemis_pf6_plain': artemis}[plugin_id].setup(ctx)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for codec in ctx.archive_codecs.values():
        assets.register_archive_codec(codec)
    for codec in ctx.image_codecs.values():
        assets.register_image_codec(codec)
    for codec in ctx.formats.values():
        formats.register(codec)
    assert not assets.list_profiles()
    return assets, formats


def _noa(name, data):
    name = name.encode('ascii') + b'\0'
    size = 4 + noa.ENTRY.size + 4 + len(name)
    entry = noa.ENTRY.pack(len(data), noa.FILE, 0, noa.SECTION.size + size, 20, 0)
    directory = pack('<I', 1) + entry + pack('<I', len(name)) + name
    body = noa.SECTION.pack(b'DirEntry', size) + directory
    body += noa.SECTION.pack(b'filedata', len(data)) + data
    return noa.HEADER.pack(b'Entis\x1a\0\0', 0x02000400, 0, b'ERISA-Archive file', len(body)) + body


def _eri():
    info = eri_gamma.IMAGE.pack(0x20100, 0x03020000, -1, 0x04000001, 9, -10, 32, 0, 0, 0, 0, 3, 0, 0, 0)
    hdr = noa.SECTION.pack(b'FileHdr ', 20) + pack('<5I', 0x20100, 1, 1, 1, 0)
    hdr += noa.SECTION.pack(b'ImageInf', len(info)) + info
    frame = noa.SECTION.pack(b'ImageFrm', 5) + b'\1\0\0\0\0'
    body = noa.SECTION.pack(b'Header  ', len(hdr)) + hdr + noa.SECTION.pack(b'Stream  ', len(frame)) + frame
    raw = b'Entis\x1a\0\0' + bytes(48) + pack('<Q', len(body)) + body
    return eri_gamma.encoded_pixels(raw, eri_gamma.envelope(raw), bytes([42, 71, 84, 255]) * 90)


def _entis(root):
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n<xscript>\n'
        '<msg @l="10" char="0" flags="0" index="0" line="10" name_EN="Alice" name_JA="アリス" '
        'name_ZHTW="愛麗絲" text_EN="Hello" text_JA="こんにちは" text_ZHTW="你好" timeout="" voices=""/>\n'
        '</xscript>\n'
    ).encode()
    (root / 'Script.NOA').write_bytes(_noa('chapter.srcxml', xml))
    (root / 'patch1.noa').write_bytes(_noa('face.eri', _eri()))


def _bgi(root):
    for name in ('SysPrg.ARC', 'system.arc'):
        (root / name).touch()
    folder = root / 'Archive'
    folder.mkdir()
    raw, _ = scenario(['こんにちは'])
    dsc = dsc_fixture(raw, len(raw), len(raw))
    (folder / 'data01000.arc').write_bytes(own_archive([('chapter', dsc)]))
    cbg, _ = own_image()
    (folder / 'data02100.arc').write_bytes(own_archive([('face', cbg), ('pose', cbg)]))


def _entis_nested(root):
    _entis(root)
    (root / 'patch1.noa').unlink()
    (root / 'system.noa').write_bytes(_noa('menu.noa', _noa('face.eri', _eri())))


def _artemis(root):
    (root / 'iarsys64.dll').touch()
    script = (b'astver = 2.0\r\nast = {\r\nen = {\r\nname = {"a", "Alice"},\r\n'
              b'"Hello",\r\n},\r\ncn = {\r\n},\r\n}\r\n')
    png = encode_rgba_png(2, 1, b'\x11\x22\x33\xff' * 2)
    entries = [(b'script\\scene.ast', script)]
    entries.extend((f'face{i}.png'.encode(), png) for i in range(9))
    entries.extend((f'other{i}.dat'.encode(), b'opaque') for i in range(9))
    tail = pack('<I', 20) + bytes(12 + len(entries) * 8)
    size = 4 + sum(16 + len(path) for path, _ in entries) + len(tail)
    index = b'pf6' + pack('<II', size, len(entries))
    payload = b''
    for path, data in entries:
        index += pack('<I', len(path)) + path + pack('<III', 0, 7 + size + len(payload), len(data))
        payload += data
    (root / 'test.pfs.003').write_bytes(index + tail + payload)


@pytest.mark.parametrize('build,engine,locale,source,speaker,images', [
    (_bgi, extras_bgi, 'ja', 'こんにちは', 'Owned speaker', 2),
    (_entis, extras_entis, 'ja', 'こんにちは', 'アリス', 1),
    (_entis, extras_entis, 'en', 'Hello', 'Alice', 1),
    (_entis, extras_entis, 'zh-Hant', '你好', '愛麗絲', 1),
    (_entis_nested, extras_entis, 'ja', 'こんにちは', 'アリス', 1),
    (_artemis, extras_artemis, 'en', 'Hello', 'Alice', 9),
])
def test_native_mixed_export(tmp_path, build, engine, locale, source, speaker, images):
    root = tmp_path / 'game'
    root.mkdir()
    build(root)
    target = 'en' if build is _bgi else 'pl'
    result = scan(root, providers, source_locale=locale, target_locale=target)
    assert result.engine == engine.ENGINE and not result.issues
    assert (result.lines, result.speaker_lines, result.images) == (1, 1, images)
    assert all(e['original_sha256'] == e['noop_sha256'] != e['edited_sha256'] for e in result.evidence)
    assert validate_plan(result.profile) == engine.PLUGIN_IDS
    if build is _bgi:
        archive, = [s for s in result.profile.sources if s.name.endswith('02100.arc')]
        assert len(archive.rules) == 1 and archive.rules[0].pattern == '*'
    else:
        assert result.profile.source_locales == (locale,)
    a, f = providers(engine.PLUGIN_IDS)
    originals = {s.name: (root / s.name).read_bytes() for s in result.profile.sources}
    w = create_workspace({k: BytesIO(v) for k, v in originals.items()}, result.profile, tmp_path / 'work', a, f,
                         context=NativePackageContext(locale, target))
    noop = export_workspace(w.root, tmp_path / 'noop', a, f)
    for name, data in originals.items():
        assert (noop.root / name).read_bytes() == data

    entry, = [v for v in w.manifest['assets'] if v['kind'] == 'dialogue']
    ref = entry['codec']
    doc = f.parse(ref['codec_id'], (w.root / entry['document_path']).read_bytes(), ref['config'])
    unit, = doc.units
    assert (unit.source, unit.speaker) == (source, speaker)
    text = 'Test' if build is _bgi else 'Żółć'
    rendered = f.render(doc, {unit.key: text}, ref['config'])
    image = next(v for v in w.manifest['assets'] if v['kind'] == 'image')
    path = image['frames'][0]['image_path']
    width, height, pixels = decode_png_rgba((w.root / path).read_bytes())
    edited = bytes([pixels[0] ^ 1]) + pixels[1:]
    out = export_workspace(w.root, tmp_path / 'edited', a, f,
                           document_replacements={entry['document_path']: rendered},
                           image_replacements={path: encode_rgba_png(width, height, edited)})
    fresh, formats = providers(engine.PLUGIN_IDS)
    for item in (entry, image):
        name = item['source_name']
        assert (root / name).read_bytes() == originals[name]
        archive = next(s.archive for s in result.profile.sources if s.name == name)
        with (out.root / name).open('rb') as stream:
            index = fresh.inspect(archive.codec_id, stream, archive.config)
            payload = BytesIO()
            fresh.read_member(archive.codec_id, stream, index, item['member_key'], payload, archive.config)
        codec = item['codec']
        if item is entry:
            parsed = formats.parse(codec['codec_id'], payload.getvalue(), codec['config'])
            assert [(u.source, u.speaker) for u in parsed.units] == [(text, speaker)]
        else:
            decoded = fresh.decode(codec['codec_id'], payload.getvalue(), codec['config'])
            assert decode_png_rgba(decoded.frames[0].png) == (width, height, edited)


@pytest.mark.parametrize('locale', ['pl', 'tr', 'xx'])
def test_bgi_rejects_unsupported_target_and_unprobed_locales(tmp_path, locale):
    _bgi(tmp_path)
    result = scan(tmp_path, providers, target_locale=locale)
    assert result.profile is None and not result.images and result.issues['encoding']


@pytest.mark.parametrize('engine,paths', [
    (extras_bgi, {'archive/data01000.arc', 'sub/sysprg.arc', 'system.arc'}),
    (extras_bgi, {'archive/data02000.arc', 'sysprg.arc', 'system.arc'}),
    (extras_entis, {'script.noa', 'other/patch1.noa'}),
    (extras_artemis, {'data.pfs', 'other/iarsys64.dll'}),
    (extras_artemis, {'data.pfs', 'data.pfs.000', 'iarsys64.dll'}),
])
def test_partial_or_mixed_layout_never_claimed(engine, paths):
    assert not engine.matches(paths)


def test_bgi_flat_archives_accept_native_roundtrip_and_refuse_mixed_locations(tmp_path):
    _bgi(tmp_path)
    folder = tmp_path / 'Archive'
    for path in folder.glob('*.arc'):
        path.rename(tmp_path / path.name)
    result = scan(tmp_path, providers, source_locale='ja', target_locale='en')
    assert result.engine == extras_bgi.ENGINE and not result.issues
    assert (result.lines, result.speaker_lines, result.images) == (1, 1, 2)
    assert validate_plan(result.profile) == extras_bgi.PLUGIN_IDS
    assert len(result.evidence) == 2
    for trial in result.evidence:
        assert trial['original_sha256'] == trial['noop_sha256'] != trial['edited_sha256']
    rejected = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert rejected.profile is None and rejected.issues['encoding'] and not rejected.images
    (folder / 'data02101.arc').write_bytes((tmp_path / 'data02100.arc').read_bytes())
    mixed = scan(tmp_path, providers, source_locale='ja', target_locale='en')
    assert mixed.profile is None and mixed.issues['ambiguous'] and not mixed.evidence


def test_no_guessing_duplicate_scenario_precedence(tmp_path):
    _bgi(tmp_path)
    folder = tmp_path / 'Archive'
    (folder / 'data01100.arc').write_bytes((folder / 'data01000.arc').read_bytes())
    result = scan(tmp_path, providers)
    assert result.profile is None and result.issues['ambiguous'] == 2


def test_artemis_rejects_case_collision_hidden_by_ordinal_names(tmp_path):
    _artemis(tmp_path)
    path = tmp_path / 'test.pfs.003'
    path.write_bytes(path.read_bytes().replace(b'face1.png', b'FACE0.PNG'))
    result = scan(tmp_path, providers, target_locale='pl')
    assert result.profile is None and result.issues['unsupported']


def test_reject_unsupported_signatures_and_languages(tmp_path):
    assert not extras_bgi.candidates('archive/data01000.arc', bytes(256), ())
    assert not extras_bgi.binding('archive/data02000.arc', 'a', b'CompressedBG___\0' + bytes(30) + b'\2\0', ())
    assert not extras_artemis.candidates('test.pfs', b'pf8' + pack('<II', 1234, 19), ())
    assert not extras_artemis.candidates('test.pfs', b'pf6' + pack('<II', 1234, 104), ())
    assert not extras_entis.candidates('script.noa', bytes(256), ())
    _entis(tmp_path)
    assert scan(tmp_path, providers, source_locale='fr').profile is None
