"""Synthetic Japanese HFA jobs, without assets, runtimes or game profiles."""
from dataclasses import replace
from io import BytesIO
import struct

import pytest

from plugins.vn_hunex.ctd import CtdScript, CONFIG
from plugins.vn_hunex.lenzu import expand, pack, MAX_TEXT
from plugins.vn_hunex.plugin import setup
from scriptneko.formats import FormatRegistry, FormatError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import PluginContext
from scriptneko.vn_auto.scan import scan, validate_plan
from test_rewrite_hfa import fixture


def providers(ids):
    assert ids == ('vn_hunex',)
    ctx = PluginContext('vn_hunex')
    setup(ctx)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for c in ctx.archive_codecs.values():
        assets.register_archive_codec(c)
    for c in ctx.formats.values():
        formats.register(c)
    assert not assets.list_profiles()
    return assets, formats


@pytest.mark.parametrize('size', [1, 2, 42, 127, 128, 129, 256, 511, 3507])
def test_literal_boundaries(size):
    raw = bytes(i % 251 for i in range(size))
    stream = pack(raw)
    assert expand(stream) == raw
    assert stream[567] == 128 - min(size, 128)
    for damage in (stream[1:], stream[:-1], stream + b'\0',
                   stream[:32] + struct.pack('<I', MAX_TEXT + 1) + stream[36:],
                   stream[:36] + bytes([stream[36] ^ 1]) + stream[37:],
                   stream[:55] + bytes(512) + stream[567:]):
        with pytest.raises(FormatError):
            expand(damage)


def test_lz_match_and_invalid_distance():
    # A two-leaf table: bit 0 means length 1 and bit 1 means length 0.
    # Literal pair then copy two bytes from two bytes back.
    template = pack(b'ABAB')
    bits = '00' + '01000001' + '01000010' + '111' + '0000000' + '0000'
    head = template[:55] + struct.pack('<II', 1, 2) + bytes(504)
    encoded = head + int(bits, 2).to_bytes(4, 'big')
    assert expand(encoded) == b'ABAB'
    for pos in (0, 4, 10):
        with pytest.raises(FormatError):
            expand(head + (int(bits, 2) ^ (1 << pos)).to_bytes(4, 'big'))


def test_unqualified_overlapping_copy_and_deep_codes_are_rejected():
    # These bits describe AB followed by a copy of three bytes from two
    # bytes back. A repeating-copy decoder would silently accept ABABA.
    template = pack(b'ABABA')
    head = template[:55] + struct.pack('<II', 1, 2) + bytes(504)
    bits = '00' + '01000001' + '01000010' + '101' + '0000000' + '0000'
    with pytest.raises(FormatError):
        expand(head + int(bits, 2).to_bytes(4, 'big'))
    # A skewed table still encodes symbol zero as a one-bit zero, but
    # unused symbols exceed this variant's supported depth.
    weights = [1 << i for i in reversed(range(16))] + [0] * 112
    invalid = pack(b'A')[:55] + struct.pack('<128I', *weights) + bytes.fromhex('1040')
    with pytest.raises(FormatError):
        expand(invalid)


def test_ctd_keeps_control_structure_blank_slots_and_native_ids():
    c = CtdScript()
    raw = pack('　朝です　\r\n   \r\n@o<空|そら>^@p-3/ [onpu]\r\n'.encode())
    doc = c.parse(raw, CONFIG)
    assert [u.key for u in doc.units] == ['ctd-000000', 'ctd-000002']
    assert all(u.speaker is None for u in doc.units)
    assert c.render(doc, {u.key: u.source for u in doc.units}, CONFIG) == raw
    changed = c.render(doc, {'ctd-000000': 'Dzień dobry', 'ctd-000002': '@o<Sky|sky>^@p-3/ [onpu]'}, CONFIG)
    assert expand(changed) == '　Dzień dobry　\r\n   \r\n@o<Sky|sky>^@p-3/ [onpu]\r\n'.encode()
    for bad in ('', ' ', 'a\nb', 'a\rb', '\u2028', '<A|B>', '@oTest', 'x^', '[swel]', 'x\0', 'a '):
        with pytest.raises(FormatError):
            c.render(doc, {'ctd-000000': bad}, CONFIG)
    with pytest.raises(FormatError):
        c.render(doc, {'ctd-000002': '@o<Sky|sky>^@p-4/ [onpu]'}, CONFIG)
    with pytest.raises(FormatError):
        c.render(replace(doc, units=doc.units[::-1]), {}, CONFIG)
    for bad in (b'a\r', b'a\n', b'\xff\r\n', b'a\nb\r\n', b'\xef\xbb\xbfX\r\n'):
        with pytest.raises(FormatError):
            c.parse(pack(bad), CONFIG)


def test_hfa_japanese_table_rebuild_and_fresh_read(tmp_path):
    root = tmp_path / 'game'
    root.mkdir()
    entries = [(f'script_text_{lang}.ctd', pack(f'おはよう\r\n{lang}\r\n'.encode()))
               for lang in ('zc', 'ja', 'en', 'zt')]
    p = root / 'different-name.hfa'
    p.write_bytes(fixture(entries))
    (root / 'ignored-media.hfa').write_bytes(fixture())
    r = scan(root, providers, target_locale='pl')
    assert r.lines == 2 and r.images == r.speaker_lines == 0
    assert r.profile.source_locales == ('ja',)
    a, f = providers(validate_plan(r.profile))
    w = create_workspace({p.name: BytesIO(p.read_bytes())}, r.profile, tmp_path / 'project', a, f,
                         context=NativePackageContext('ja', 'pl'), import_kinds=['dialogue'])
    entry, = w.manifest['assets']
    doc = f.parse('vn_hunex:ctd', (w.root / entry['document_path']).read_bytes(), CONFIG)
    rendered = f.render(doc, {'ctd-000000': 'Żółć'}, CONFIG)
    noop = export_workspace(w.root, tmp_path / 'noop', a, f)
    assert (noop.root / p.name).read_bytes() == p.read_bytes()
    output = export_workspace(w.root, tmp_path / 'out', a, f,
                              document_replacements={entry['document_path']: rendered})
    archive = r.profile.sources[0].archive
    fresh, _ = providers(('vn_hunex',))
    with (output.root / p.name).open('rb') as stream:
        index = fresh.inspect(archive.codec_id, stream, archive.config)
        for m, (name, body) in zip(index.members, entries, strict=True):
            result = BytesIO()
            fresh.read_member(archive.codec_id, stream, index, m.key, result, archive.config)
            assert m.name == name
            if name == 'script_text_ja.ctd':
                assert expand(result.getvalue()) == 'Żółć\r\nja\r\n'.encode()
            else:
                assert result.getvalue() == body
    for invalid in [entries[:-1], entries[:1] + [('script_text_ja.ctd', b'bad')] + entries[2:]]:
        p.write_bytes(fixture(invalid))
        assert not scan(root, providers, target_locale='pl').profile
