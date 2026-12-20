# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from struct import pack
import pytest
from scriptneko.sdk import NativePackageContext, GameAssetError, FormatError
from plugins.vn_gamemaker_red_strings.preformat_literals import PreformatLiterals, VARIANT as TEXT, template
from plugins.vn_gamemaker_red_strings.preformat_markers import positions, parse as parse_markers, relocate, verify
from plugins.vn_gamemaker_red_strings.preformat_pair import PreformatMarkerPair, VARIANT

CONFIG = {'variant': VARIANT, 'source_locale': 'en',
          'preformat_file': 'text_en/Club/owned.ute.preformat',
          'marker_file': 'text_en/Club/owned.ute_markers.ini'}
CONTEXT = NativePackageContext('en', 'pl')


def markers(raw):
    entries = positions(raw)
    data = pack('<II', 402, len(entries))
    for name, position in entries.items():
        key = name.encode('utf8')
        data += pack('<II', 1, len(key)) + key + pack('<Id', 0, position)
    return b'[MARKERS]\r\nmk="' + data.hex().upper().encode() + b'"\r\n'


def fixture():
    raw = b'[SETMARKER:start]\r\n[NAME:Brandeis][ID:owned]Hello %KEY% friend.[CONTINUE]\r\n[CLEAR]Unauthored prose.//immutable comment\r\n[SETMARKER:end][END]'
    return raw, {CONFIG['preformat_file']: BytesIO(raw), CONFIG['marker_file']: BytesIO(markers(raw))}


def test_native_literals_explicit_names_tokens_and_growth_marker_positions():
    raw, _ = fixture(); codec = PreformatLiterals(); config = {'variant': TEXT}
    doc = codec.parse(raw, config)
    assert [u.source for u in doc.units] == ['Hello', 'friend.', 'Unauthored prose.']
    assert [u.speaker for u in doc.units] == ['Brandeis', 'Brandeis', None]
    assert codec.render(doc, {}, config) == raw
    edited = codec.render(doc, {u.key: u.source + ' 日本語 longer' for u in doc.units}, config)
    result = relocate(raw, edited, markers(raw)); verify(edited, parse_markers(result))
    assert template(codec.parse(edited, config)) == template(doc)
    assert parse_markers(result).cells[-1].position > parse_markers(markers(raw)).cells[-1].position
    assert b'//immutable comment\r\n' in edited and b'%KEY%' in edited
    for bad in ('[SCRIPT:owned]', '%OTHER%', 'bad//comment', 'emoji\U0001f600'):
        with pytest.raises(FormatError):
            codec.render(doc, {doc.units[0].key: bad}, config)
    class Evil(dict):
        def items(self):
            object.__setattr__(doc, 'units', ())
            return super().items()
    with pytest.raises(FormatError):
        codec.render(doc, Evil({doc.units[0].key: 'changed'}), config)


def test_pair_native_noop_full_output_factory_and_fresh_edited_readback():
    raw, sources = fixture(); codec = PreformatMarkerPair()
    index = codec.inspect(sources, CONFIG, context=CONTEXT)
    out = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {}, out, CONFIG, context=CONTEXT)
    assert {n: s.getvalue() for n, s in out.items()} == {n: s.getvalue() for n, s in sources.items()}
    fmt = PreformatLiterals(); doc = fmt.parse(raw, {'variant': TEXT})
    edited = fmt.render(doc, {doc.units[0].key: 'Owned longer translation'}, {'variant': TEXT})
    class WriteOnly:
        def __init__(self): self.buffer = BytesIO()
        def seek(self, *args): return self.buffer.seek(*args)
        def tell(self): return self.buffer.tell()
        def write(self, value): return self.buffer.write(value)
    sinks = {n: WriteOnly() for n in sources}
    codec.rebuild(sources, index, {'scene': BytesIO(edited)}, sinks, CONFIG, context=CONTEXT)
    built = {n: BytesIO(s.buffer.getvalue()) for n, s in sinks.items()}
    fresh = codec.inspect(built, CONFIG, context=CONTEXT); captured = []
    @contextmanager
    def output(key):
        sink = BytesIO(); yield sink; captured.append((key, sink.getvalue()))
    codec.read_members(built, fresh, ('scene',), output, CONFIG, context=CONTEXT)
    assert captured == [('scene', edited)]
    verify(edited, parse_markers(built[CONFIG['marker_file']].getvalue()))
    assert all(s.getvalue() == (raw if n.endswith('.preformat') else markers(raw)) for n, s in sources.items())


def test_pair_refuses_wrong_locale_opaque_control_edits_and_bad_marker_proof():
    raw, sources = fixture(); codec = PreformatMarkerPair(); index = codec.inspect(sources, CONFIG, context=CONTEXT)
    with pytest.raises(GameAssetError):
        codec.inspect(sources, CONFIG, context=NativePackageContext('ja', 'pl'))
    for bad in (raw.replace(b'Brandeis', b'Donovan'), raw.replace(b'%KEY%', b'%OTHER%')):
        sinks = {n: BytesIO() for n in sources}
        with pytest.raises(GameAssetError):
            codec.rebuild(sources, index, {'scene': BytesIO(bad)}, sinks, CONFIG, context=CONTEXT)
        assert all(not s.getvalue() for s in sinks.values())
    broken = dict(sources); broken[CONFIG['marker_file']] = BytesIO(markers(raw).replace(b'92010000', b'93010000'))
    with pytest.raises(GameAssetError):
        codec.inspect(broken, CONFIG, context=CONTEXT)
    with pytest.raises(GameAssetError):
        codec.read_members(sources, index, ('scene', 'scene'), lambda _: BytesIO(), CONFIG, context=CONTEXT)


def test_duplicate_marker_tag_uses_last_native_set_position():
    raw = b'[SETMARKER:again]First.\r\n[SETMARKER:again]Last.'
    result = relocate(raw, raw.replace(b'First.', b'First longer owned text.'), markers(raw))
    cell, = parse_markers(result).cells
    assert cell.position == positions(raw.replace(b'First.', b'First longer owned text.'))['again']
