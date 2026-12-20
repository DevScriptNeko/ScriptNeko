"""Owned synthetic NSA data. No original game bytes or external tool execution."""
from dataclasses import replace
from io import BytesIO
import struct
import unittest

from plugins.vn_ponscripter.archive import CHUNK, NSAArchiveCodec, VARIANT
from scriptneko.sdk import GameAssetError
from plugins.vn_ponscripter.scenario import CONFIG as SCENARIO_CONFIG, LITERAL_HASH_CONFIG, UminekoWHScenario
from scriptneko.sdk import FormatError

CONFIG = {'variant': VARIANT}
SCRIPT_PREFIX = '*define\ntextgosub *owned_handler\n'


def fixture(files=None, padding=b'own-index-padding'):
    if files is None:
        files = [('scene/own.txt', b'Owned synthetic prose', 0, None)]
    base = 6 + sum(len(name.encode('cp932')) + 14 for name, *_ in files) + len(padding)
    metadata, data = bytearray(struct.pack('>HI', len(files), base)), bytearray()
    for name, payload, method, original in files:
        metadata += name.encode('cp932') + b'\0' + bytes([method])
        metadata += struct.pack('>III', len(data), len(payload), len(payload) if original is None else original)
        data += payload
    return bytes(metadata) + padding + bytes(data)


class NSARewriteTests(unittest.TestCase):
    def setUp(self):
        self.codec = NSAArchiveCodec()

    def read(self, source, index, key):
        result = BytesIO()
        self.codec.read_member(source, index, key, result, CONFIG)
        return result.getvalue()

    def test_raw_names_order_and_empty_member(self):
        raw = fixture([('画像\\own.png', b'own-png-placeholder', 0, None), ('empty.txt', b'', 0, None)])
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([m.name for m in index.members], ['画像/own.png', 'empty.txt'])
        self.assertEqual([self.read(source, index, m.key) for m in index.members], [b'own-png-placeholder', b''])

    def test_noop_and_identical_replacement_are_exact(self):
        raw = fixture()
        for replacements in ({}, {'member-000000': BytesIO(b'Owned synthetic prose')}):
            source, output = BytesIO(raw), BytesIO()
            index = self.codec.inspect(source, CONFIG)
            self.codec.rebuild(source, index, replacements, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)

    def test_edit_appends_preserves_opaque_members_and_directory_padding(self):
        raw = fixture([('edit.txt', b'old', 0, None), ('opaque.bin', b'opaque-not-compressed-fixture', 99, 100)])
        source, output = BytesIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        original_opaque = index.members[1].state
        self.codec.rebuild(source, index, {index.members[0].key: BytesIO(b'new longer text')}, output, CONFIG)
        rebuilt = output.getvalue()
        self.assertEqual(rebuilt[index.state.base:len(raw)], raw[index.state.base:])
        self.assertTrue(rebuilt.endswith(b'new longer text'))
        again = self.codec.inspect(BytesIO(rebuilt), CONFIG)
        self.assertEqual(again.members[1].state, original_opaque)
        self.assertEqual(self.read(BytesIO(rebuilt), again, again.members[0].key), b'new longer text')
        self.assertIn(b'own-index-padding', rebuilt[:again.state.base])

    def test_empty_replacement_and_raw_only_rejection(self):
        for method, name in ((1, 'image.bin'), (0, 'image.spb'), (0, 'image.nbz')):
            raw = fixture([(name, b'opaque', method, None)])
            source = BytesIO(raw)
            index = self.codec.inspect(source, CONFIG)
            with self.assertRaises(GameAssetError):
                self.read(source, index, index.members[0].key)
            output = BytesIO()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {index.members[0].key: BytesIO(b'x')}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
            self.codec.rebuild(source, index, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)
        source, output = BytesIO(fixture()), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {index.members[0].key: BytesIO()}, output, CONFIG)
        rebuilt = BytesIO(output.getvalue())
        result = self.codec.inspect(rebuilt, CONFIG)
        self.assertEqual(self.read(rebuilt, result, result.members[0].key), b'')

    def test_invalid_names_collision_offsets_and_lengths_rejected(self):
        for name in ('../x', 'C:/x', '/x', 'x/CON.txt', 'x//y'):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture([(name, b'x', 0, None)])), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture([('A.txt', b'a', 0, None), ('a.txt', b'b', 0, None)])), CONFIG)
        raw = bytearray(fixture())
        struct.pack_into('>I', raw, 2, len(raw) + 1)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(raw), CONFIG)
        for raw in (fixture()[:-1], fixture([('x', b'data', 0, 9)]), b'\0', b'not-nsa'):
            with self.subTest(raw_size=len(raw)), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)

    def test_metadata_binding_aliases_and_unknown_keys(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        for forged in (replace(index, codec_id='other:codec'), replace(index, members=tuple(list(index.members)))):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, forged, {}, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'foreign': BytesIO(b'x')}, BytesIO(), CONFIG)
        source.seek(6)
        source.write(b'X')
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, BytesIO(), CONFIG)
        self.assertEqual(error.exception.code, 'conflict')

    def test_forged_private_records_cannot_redirect_or_admit_unsupported_members(self):
        for method in (0, 1):
            source = BytesIO(fixture([('own.bin', b'Owned payload', method, None)]))
            index = self.codec.inspect(source, CONFIG)
            original = index.members[0]
            records = [replace(original.state, offset=0), replace(original.state, fields_at=2),
                       replace(original.state, stored=1), replace(original.state, original=1),
                       replace(original.state, method=4), replace(original.state, method=float(method)),
                       replace(original.state, raw_supported=1),
                       replace(original.state, raw_supported=not original.state.raw_supported),
                       None]
            if method:
                records.append(replace(original.state, method=0, raw_supported=True))
            for record in records:
                members = (replace(original, state=record),)
                # Public ArchiveMember equality intentionally omits state.
                self.assertEqual(members, index.members)
                forged = replace(index, members=members, state=replace(index.state, members=members))
                for action in ('read', 'rebuild'):
                    with self.subTest(method=method, record=record, action=action):
                        output = BytesIO()
                        with self.assertRaises(GameAssetError) as error:
                            if action == 'read':
                                self.codec.read_member(source, forged, original.key, output, CONFIG)
                            else:
                                self.codec.rebuild(source, forged, {original.key: BytesIO(b'new')}, output, CONFIG)
                        self.assertEqual(error.exception.code, 'index')
                        self.assertEqual(output.getvalue(), b'')

    def test_forged_metadata_extents_are_rejected_before_output(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        for changes in ({'base': -1}, {'base': 2**40}, {'base': float(index.state.base)},
                        {'size': float(index.state.size)}, {'metadata': b''}):
            output = BytesIO()
            with self.subTest(changes=changes), self.assertRaises(GameAssetError) as error:
                self.codec.rebuild(source, replace(index, state=replace(index.state, **changes)), {}, output, CONFIG)
            self.assertEqual(error.exception.code, 'index')
            self.assertEqual(output.getvalue(), b'')

    def test_chunked_reads_and_partial_binary_reads(self):
        class Partial(BytesIO):
            def read(self, requested=-1):
                if not 0 < requested <= CHUNK:
                    raise AssertionError('unbounded read')
                return super().read(min(requested, 137))
        data = bytes(range(256)) * 1200
        source, output = Partial(fixture([('large.bin', data, 0, None)])), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual(self.read(source, index, index.members[0].key), data)
        self.codec.rebuild(source, index, {index.members[0].key: Partial(b'replaced')}, output, CONFIG)
        self.assertTrue(output.getvalue().endswith(b'replaced'))

    def test_explicit_config_and_empty_output(self):
        for config in ({}, {'variant': 'guess'}, CONFIG | {'keys': True}):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture()), config)
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, BytesIO(b'existing'), CONFIG)


class WHScenarioTests(unittest.TestCase):
    def setUp(self):
        self.codec = UminekoWHScenario()

    def parse(self, text):
        return self.codec.parse((SCRIPT_PREFIX + text).encode('utf-8'), SCENARIO_CONFIG)

    def test_only_explicit_english_segments_are_units_and_noop_is_exact(self):
        text = '; owned fixture\r\nlangjp^日本語^\\\r\nlangen^English one^@^English two^\\\r\nlsp 1,"UI argument",0,0\r\n'
        document = self.parse(text)
        self.assertEqual([unit.source for unit in document.units], ['English one', 'English two'])
        self.assertEqual(self.codec.render(document, {}, SCENARIO_CONFIG), (SCRIPT_PREFIX + text).encode('utf-8'))
        self.assertEqual(self.codec.render(document, {u.key: u.source for u in document.units}, SCENARIO_CONFIG), (SCRIPT_PREFIX + text).encode('utf-8'))

    def test_empty_shorter_longer_and_unicode_keep_keys_and_controls(self):
        document = self.parse('langjp^Original JP^\\\nlangen^First^@^Second^\\\n')
        first, second = document.units
        for value in ('', 'x', 'Żółć 日本語 😀', 'long ' * 100 + 'text'):
            with self.subTest(length=len(value)):
                output = self.codec.render(document, {first.key: value}, SCENARIO_CONFIG)
                self.assertEqual(output, (SCRIPT_PREFIX + 'langjp^Original JP^\\\nlangen^' + value + '^@^Second^\\\n').encode('utf-8'))
                again = self.codec.parse(output, SCENARIO_CONFIG)
                expected = ([(first.key, value)] if value else []) + [(second.key, second.source)]
                self.assertEqual([(u.key, u.source) for u in again.units], expected)

    def test_inline_tokens_remain_outside_translated_spans(self):
        document = self.parse('langen^One!w800Two#ff0000Three~i~Four{%count}Five$2Six^\\\n')
        self.assertEqual([u.source for u in document.units], ['One', 'Two', 'Three', 'Four', 'Five', 'Six'])
        output = self.codec.render(document, {document.units[2].key: 'Trzy'}, SCENARIO_CONFIG)
        self.assertEqual(output, SCRIPT_PREFIX.encode() + b'langen^One!w800Two#ff0000Trzy~i~Four{%count}Five$2Six^\\\n')

    def test_bom_and_end_of_line_text(self):
        raw = b'\xef\xbb\xbf' + SCRIPT_PREFIX.encode() + b'langen^Owned prose\r\n'
        document = self.codec.parse(raw, SCENARIO_CONFIG)
        output = self.codec.render(document, {document.units[0].key: 'Changed'}, SCENARIO_CONFIG)
        self.assertEqual(output, b'\xef\xbb\xbf' + SCRIPT_PREFIX.encode() + b'langen^Changed\r\n')

    def test_control_injection_unknown_keys_and_forged_snapshots_rejected(self):
        document = self.parse('langen^Owned text^\\\n')
        key = document.units[0].key
        for value in ('^jump', 'x\nend', '@', '!w100', '#ffffff', '~i~', '{$var}', '%10', '\\', ' trailing ', 'x/'):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(document, {key: value}, SCENARIO_CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(document, {'foreign': 'Text'}, SCENARIO_CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(replace(document, units=()), {}, SCENARIO_CONFIG)

    def test_unknown_controls_command_override_and_variants_rejected(self):
        for text in ('langen^Text~unterminated\n', 'langen^Text!wX\n', 'langen^Text#bad\n',
                     'defsub langen\nlangen^Text^\n', '*langen\nreturn\n', 'defsub textgosub\n'):
            with self.subTest(text=text), self.assertRaises(FormatError):
                self.parse(text)
        for config in ({}, SCENARIO_CONFIG | {'source_language': 'jp'}, SCENARIO_CONFIG | {'variant': 'guess'}):
            with self.assertRaises(FormatError):
                self.codec.parse(b'langen^Text^\n', config)
        with self.assertRaises(FormatError):
            self.codec.parse(b'\xff\0', SCENARIO_CONFIG)

    def test_textgosub_marker_continuations_and_required_binding(self):
        document = self.parse('langen^Owned^outside token^inside token^\\\n')
        self.assertEqual([u.source for u in document.units], ['Owned', 'outside token', 'inside token'])
        with self.assertRaises(FormatError):
            self.codec.parse(b'langen^Text^\n', SCENARIO_CONFIG)

    def test_entire_crlf_script_keeps_binding_controls_and_opaque_bytes(self):
        raw = ('*define\r\ntextgosub *owned_handler\r\n'
               'langjp^Owned Japanese branch^\\\r\n'
               'langen^Owned English^@^Second span^\\\r\n'
               'lsp 1,"Owned UI argument",0,0\r\n').encode('utf-8')
        document = self.codec.parse(raw, SCENARIO_CONFIG)
        self.assertEqual([u.source for u in document.units], ['Owned English', 'Second span'])
        self.assertEqual(self.codec.render(document, {}, SCENARIO_CONFIG), raw)
        for replacement in ('Longer Unicode Żółć 日本語', 'X', ''):
            with self.subTest(replacement=replacement):
                changed = self.codec.render(document, {document.units[0].key: replacement}, SCENARIO_CONFIG)
                self.assertEqual(changed, raw.replace(b'Owned English', replacement.encode('utf-8')))
                self.assertEqual(changed.count(b'\r\n'), raw.count(b'\r\n'))

    def test_duplicate_mixed_line_ending_bindings_are_rejected(self):
        for bindings in ('textgosub *first\ntextgosub *second\r\n',
                         'textgosub *first\r\ntextgosub *second\n',
                         'textgosub *first\r\ntextgosub *second\r\n'):
            with self.subTest(bindings=bindings), self.assertRaises(FormatError):
                self.codec.parse((bindings + 'langen^Owned text^\r\n').encode(), SCENARIO_CONFIG)

    def test_explicit_literal_hash_variant_preserves_colors_and_literal_hashes(self):
        raw = (SCRIPT_PREFIX + 'langen^Owned room #1234 text#ff00aaSecond##Last^\\\n').encode()
        with self.assertRaises(FormatError):
            self.codec.parse(raw, SCENARIO_CONFIG)
        doc = self.codec.parse(raw, LITERAL_HASH_CONFIG)
        self.assertEqual([u.source for u in doc.units], ['Owned room #1234 text', 'Second', 'Last'])
        self.assertEqual(self.codec.render(doc, {}, LITERAL_HASH_CONFIG), raw)
        changed = self.codec.render(doc, {doc.units[0].key: 'Owned translated #9 room'}, LITERAL_HASH_CONFIG)
        self.assertEqual(changed, raw.replace(b'Owned room #1234 text', b'Owned translated #9 room'))

    def test_literal_hash_variant_cannot_inject_color_or_hash_escape(self):
        raw = (SCRIPT_PREFIX + 'langen^Owned #1 room^\\\n').encode()
        doc = self.codec.parse(raw, LITERAL_HASH_CONFIG)
        for value in ('New #123456 color', 'New ## escape', 'New #@ wait', 'New #\\ page'):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: value}, LITERAL_HASH_CONFIG)

    def test_snapshot_binds_exact_hash_variant_even_without_hash_tokens(self):
        raw = (SCRIPT_PREFIX + 'langen^Owned text^\\\n').encode()
        doc = self.codec.parse(raw, SCENARIO_CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {}, LITERAL_HASH_CONFIG)


if __name__ == '__main__':
    unittest.main()
