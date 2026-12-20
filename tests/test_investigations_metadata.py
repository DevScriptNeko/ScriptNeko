# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container import investigations_metadata as metadata


class ReviewedMetadata(TestCase):
    def test_all_reviewed_tables_load_and_crlf_checkout_keeps_the_same_facts(self):
        for name in metadata.DIGESTS:
            self.assertIs(type(metadata.load(name)),dict)
        name='investigations_message_widths.json'
        raw=(metadata.ROOT/name).read_bytes();expected=metadata.load(name)
        self.assertNotIn(b'\r',raw)
        with TemporaryDirectory() as folder:
            root=Path(folder);(root/name).write_bytes(raw.replace(b'\n',b'\r\n'))
            with patch.object(metadata,'ROOT',root):
                self.assertEqual(metadata.load(name),expected)

    def test_changed_oversized_or_unknown_metadata_fails_closed(self):
        with self.assertRaises(GameAssetError):metadata.load('../unknown.json')
        name='investigations_message_widths.json'
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(metadata,'ROOT',root):
                with self.assertRaises(GameAssetError):metadata.load(name)
                (root/name).write_bytes(b'{}')
                with self.assertRaises(GameAssetError):metadata.load(name)
                (root/name).write_bytes(b' '*metadata.MAX_BYTES+b'x')
                with self.assertRaises(GameAssetError):metadata.load(name)
