# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from scriptneko.adapters import theora_tail


class TheoraTailTests(unittest.TestCase):
    def test_verified_packet_counts(self):
        for size, digest, frames in (
            (1_939_043, '71ecd7e6d67f9bb1ee4e787c5b075d44302b194d7060a1d5a61500cdd99c5065', 22),
            (75_963_320, '3e517de7e69adb579a5ddc882110b98479dd2a3c29dec0f26351e3b42d5c7f32', 11),
        ):
            with self.subTest(size=size), patch.object(theora_tail, 'file_digest') as check:
                source = Mock()
                source.seek.return_value = size
                check.return_value.hexdigest.return_value = digest
                self.assertEqual(theora_tail.hold_frames(source), frames)
                check.assert_called_once_with(source, 'sha256')
                source.seek.assert_called_with(0)

    def test_only_exact_content_is_padded(self):
        data = b'OggS-example'
        entry = (sha256(data).hexdigest(), 11)
        with patch.dict(theora_tail._TAILS, {len(data): entry}):
            for content, expected in ((data, 11), (b'X' + data[1:], 0), (data[:-1], 0)):
                with self.subTest(content=content), BytesIO(content) as source:
                    source.seek(2)
                    self.assertEqual(theora_tail.hold_frames(source), expected)
                    self.assertEqual(source.tell(), 0)

    def test_unrelated_sizes_skip_hashing(self):
        with patch.object(theora_tail, 'file_digest') as check, BytesIO(b'OggS') as source:
            source.seek(4)
            self.assertEqual(theora_tail.hold_frames(source), 0)
            check.assert_not_called()
            self.assertEqual(source.tell(), 0)
