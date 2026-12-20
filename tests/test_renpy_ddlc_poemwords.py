"""Owned word lists only; no game content. SPDX-License-Identifier: GPL-3.0-only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugins.vn_renpy_container.poemwords import PoemWords, VARIANT
from plugins.vn_renpy_container.archive import RPA3Python2ArchiveCodec, PY2_VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, FormatError, GameAssetError, GameAssetRule,
                            GameProfile, GameSource, NativePackageContext)
from tests.test_rewrite_renpy_container import fixture

CONFIG = {'variant': VARIANT}
OWNED = b'# synthetic comment\r\n\r\nplanet,1,2,3\r\njoy,3,1,2\r\n# opaque comment\r\nsun-light,2,3,1'


class PoemWordsTests(unittest.TestCase):
    def setUp(self):
        self.codec = PoemWords()

    def fail_code(self, expected, function):
        with self.assertRaises(FormatError) as error:
            function()
        self.assertEqual(error.exception.diagnostic.code, expected)

    def test_projection_noop_and_unicode_edits_preserve_scores_comments_line_endings(self):
        document = self.codec.parse(OWNED, CONFIG)
        self.assertEqual([unit.source for unit in document.units], ['planet', 'joy', 'sun-light'])
        self.assertEqual(self.codec.render(document, {}, CONFIG), OWNED)
        changes = {document.units[0].key: 'żółw', document.units[2].key: '夜の夢'}
        actual = self.codec.render(document, changes, CONFIG)
        self.assertEqual(actual, '# synthetic comment\r\n\r\nżółw,1,2,3\r\njoy,3,1,2\r\n# opaque comment\r\n夜の夢,2,3,1'.encode())
        self.assertEqual([unit.source for unit in self.codec.parse(actual, CONFIG).units], ['żółw', 'joy', '夜の夢'])

    def test_edits_cannot_change_row_structure_or_inject_renpy_controls(self):
        document = self.codec.parse(OWNED, CONFIG)
        key = document.units[0].key
        for target in ('', ' leading', 'trailing ', 'row,1,2,3', 'a\nb', '#comment', '[expr]',
                       '{tag}', '%s', 'escape\\n', 'a\x00b', '\ud800', 'a' * 101):
            with self.subTest(target=repr(target)):
                self.fail_code('word', lambda: self.codec.render(document, {key: target}, CONFIG))
        self.fail_code('unknown_key', lambda: self.codec.render(document, {'missing': 'valid'}, CONFIG))

    def test_malformed_native_rows_and_unsupported_encoding_are_refused(self):
        cases = (b'word,1,2\r\n', b'word,1,2,4\n', b'word,01,2,3', b'wo,rd,1,2,3',
                 b'# comment\nword,1,2,3\x00', b'# comment\nword,1,2,3\r', b'\xff,1,2,3',
                 b'\xef\xbb\xbfword,1,2,3', b'# only comment')
        for raw in cases:
            with self.subTest(raw=repr(raw)), self.assertRaises(FormatError):
                self.codec.parse(raw, CONFIG)

    def test_public_document_snapshot_cannot_be_forged(self):
        document = self.codec.parse(OWNED, CONFIG)
        for forged in (replace(document, units=()), replace(document, state=None),
                       replace(document, raw=OWNED.replace(b'planet', b'cosmos')),
                       replace(document, format_id='other:format')):
            self.fail_code('snapshot', lambda: self.codec.render(forged, {}, CONFIG))

    def test_variant_and_mapping_are_bounded(self):
        for config in ({}, {'variant': 'other'}, {'variant': VARIANT, 'extra': True}, None):
            with self.subTest(config=config), self.assertRaises(FormatError):
                self.codec.parse(OWNED, config)
        self.fail_code('mapping', lambda: self.codec.render(self.codec.parse(OWNED, CONFIG), [], CONFIG))

    def test_host_keeps_scores_and_opaque_members_when_word_length_changes(self):
        self.host_roundtrip(False)

    def test_host_rejects_score_and_comment_tampering(self):
        self.host_roundtrip(True)

    def host_roundtrip(self, forged):
        original_archive = fixture([('poemwords.txt', OWNED), ('opaque.bin', b'owned opaque')])
        original_hash = sha256(original_archive).digest()
        archive_config = {'variant': PY2_VARIANT}
        profile = GameProfile('owned:poem', '1.0.0', 'Owned fixture', 'RenPy', 'Owned', (
            GameSource('game/scripts.rpa', CodecRef('vn_renpy_container:rpa3-py2', '1.0.0', archive_config),
                       (GameAssetRule('poemwords.txt', 'dialogue', CodecRef(self.codec.format_id, '1.0.0', CONFIG)),),
                       sha256(original_archive).hexdigest()),))
        assets, formats = GameAssetRegistry(), FormatRegistry()
        assets.register_archive_codec(RPA3Python2ArchiveCodec())
        formats.register(self.codec)
        with tempfile.TemporaryDirectory(prefix='owned-poem-host-') as tmp:
            root = Path(tmp)
            workspace = create_workspace({'game/scripts.rpa': BytesIO(original_archive)}, profile, root / 'workspace',
                                         assets, formats, context=NativePackageContext('en', 'pl'),
                                         import_kinds=['dialogue'], reserve_bytes=0)
            path = workspace.manifest['assets'][0]['document_path']
            document = self.codec.parse(OWNED, CONFIG)
            expected = self.codec.render(document, {document.units[0].key: 'przetłumaczona planeta'}, CONFIG)
            if forged:
                for injected in (expected.replace(b',1,2,3', b',3,2,1'),
                                 expected.replace(b'# opaque comment', b'# changed comment')):
                    with self.assertRaises(GameAssetError) as error:
                        export_workspace(workspace.root, root / 'forged', assets, formats,
                                         document_replacements={path: injected}, reserve_bytes=0)
                    self.assertEqual(error.exception.code, 'document_integrity')
            else:
                result = export_workspace(workspace.root, root / 'output', assets, formats,
                                          document_replacements={path: expected}, reserve_bytes=0)
                output = BytesIO((result.root / 'game/scripts.rpa').read_bytes())
                index = assets.inspect('vn_renpy_container:rpa3-py2', output, archive_config, version='1.0.0')
                contents = {}
                for member in index.members:
                    sink = BytesIO()
                    assets.read_member('vn_renpy_container:rpa3-py2', output, index, member.key, sink,
                                       archive_config, version='1.0.0')
                    contents[member.name] = sink.getvalue()
                self.assertEqual(contents, {'poemwords.txt': expected, 'opaque.bin': b'owned opaque'})
            self.assertEqual(sha256(original_archive).digest(), original_hash)


if __name__ == '__main__':
    unittest.main()
