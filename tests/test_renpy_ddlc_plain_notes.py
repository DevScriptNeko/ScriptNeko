"""Owned note samples and host protection. SPDX-License-Identifier: GPL-3.0-only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from plugins.vn_renpy_container.archive import RPA3Python2ArchiveCodec, PY2_VARIANT
from plugins.vn_renpy_container.plain_notes import PlainNotes, VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, FormatError, GameAssetError, GameAssetRule,
                            GameProfile, GameSource, NativePackageContext)
from tests.test_rewrite_renpy_container import fixture

CONFIG = {'variant': VARIANT}
OWNED = b'Owned first line.\r\n\r\nOwned second line!\r\n\r\nThird line.'


class PlainNotesTests(unittest.TestCase):
    def setUp(self):
        self.codec = PlainNotes()

    def test_roundtrip_localized_text_retains_blank_lines_and_crlf(self):
        doc = self.codec.parse(OWNED, CONFIG)
        self.assertEqual(len(doc.units), 3)
        self.assertEqual(self.codec.render(doc, {}, CONFIG), OWNED)
        changed = self.codec.render(doc, {doc.units[1].key: 'Żółw widzi gwiazdy.'}, CONFIG)
        self.assertEqual(changed, 'Owned first line.\r\n\r\nŻółw widzi gwiazdy.\r\n\r\nThird line.'.encode())
        self.assertEqual(self.codec.parse(changed, CONFIG).units[1].source, 'Żółw widzi gwiazdy.')

    def test_rejects_replacement_line_breaks_empty_or_binary_text(self):
        doc = self.codec.parse(OWNED, CONFIG)
        for value in ('', '   ', 'two\nlines', 'two\rlines', 'bad\x00', 'bad\u2028', '\ud800', 'x' * 4097):
            with self.subTest(value=repr(value)), self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: value}, CONFIG)
        for raw in (b'\xff', b'\xef\xbb\xbftext', b'hello\x00', b'hello\rworld', b'\n\n'):
            with self.subTest(raw=repr(raw)), self.assertRaises(FormatError):
                self.codec.parse(raw, CONFIG)

    def test_document_snapshot_is_immutable(self):
        doc = self.codec.parse(OWNED, CONFIG)
        for bad in (replace(doc, units=()), replace(doc, state=None), replace(doc, raw=OWNED.replace(b'first', b'other'))):
            with self.subTest(bad=repr(bad)), self.assertRaises(FormatError):
                self.codec.render(bad, {}, CONFIG)

    def test_host_rejects_changes_to_blank_line_bytes(self):
        archive = fixture([('owned.txt', OWNED), ('opaque.bin', b'opaque')])
        cfg = {'variant': PY2_VARIANT}
        profile = GameProfile('owned:notes', '1.0.0', 'Owned', 'RenPy', 'Owned', (
            GameSource('game/scripts.rpa', CodecRef('vn_renpy_container:rpa3-py2', '1.0.0', cfg),
                       (GameAssetRule('owned.txt', 'dialogue', CodecRef(self.codec.format_id, '1.0.0', CONFIG)),),
                       sha256(archive).hexdigest()),))
        assets, formats = GameAssetRegistry(), FormatRegistry()
        assets.register_archive_codec(RPA3Python2ArchiveCodec())
        formats.register(self.codec)
        with tempfile.TemporaryDirectory(prefix='owned-plain-note-') as temporary:
            root = Path(temporary)
            workspace = create_workspace({'game/scripts.rpa': BytesIO(archive)}, profile, root / 'workspace',
                                         assets, formats, context=NativePackageContext('en', 'pl'),
                                         import_kinds=['dialogue'], reserve_bytes=0)
            path = workspace.manifest['assets'][0]['document_path']
            doc = self.codec.parse(OWNED, CONFIG)
            normal = self.codec.render(doc, {doc.units[0].key: 'Dłuższe zdanie.'}, CONFIG)
            forged = normal.replace(b'\r\n\r\n', b'\r\n \r\n', 1)
            with self.assertRaises(GameAssetError) as error:
                export_workspace(workspace.root, root / 'forged', assets, formats,
                                 document_replacements={path: forged}, reserve_bytes=0)
            self.assertEqual(error.exception.code, 'document_integrity')
            result = export_workspace(workspace.root, root / 'edited', assets, formats,
                                      document_replacements={path: normal}, reserve_bytes=0)
            output = BytesIO((result.root / 'game/scripts.rpa').read_bytes())
            index = assets.inspect('vn_renpy_container:rpa3-py2', output, cfg, version='1.0.0')
            read = BytesIO()
            assets.read_member('vn_renpy_container:rpa3-py2', output, index, index.members[0].key, read, cfg, version='1.0.0')
            self.assertEqual(read.getvalue(), normal)
            self.assertEqual(sha256(archive).hexdigest(), profile.sources[0].sha256)


if __name__ == '__main__':
    unittest.main()
