# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic XP3 diagnostics with no real game materials."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.test_rewrite_xp3 import fixture
from tests.test_rewrite_xp3_metadata import NoPayload, fixture as metadata
from tools.xp3_profile_check import check_path, diagnose


class XP3Eligibility(unittest.TestCase):
    def test_inventory_and_signed_sets_do_not_read_payload(self):
        for signed, verify in ((False, False), (True, True)):
            result = diagnose(NoPayload(fixture()), signed=signed, verify_clear=verify)
            self.assertEqual(result['payloads_checked'], 0)
            self.assertNotIn('intro.ks', str(result))

    def test_mixed_index_never_overrides_protection(self):
        raw = metadata(tail=b'', compressed=True, chain=True)
        result = diagnose(NoPayload(raw), signed=False, verify_clear=True)
        self.assertEqual(result['flagged'], {'protected': 1})
        self.assertEqual(result['unmarked'], {'other': 1})
        self.assertEqual(result['payloads_checked'], 0)

    def test_custom_flags_and_chunks_fail_closed(self):
        for raw in (fixture(flags=64), fixture(unknown=True)):
            result = diagnose(NoPayload(raw), signed=False, verify_clear=True)
            self.assertEqual(result['state'], 'metadata_only')
            self.assertEqual(result['payloads_checked'], 0)

    def test_bad_checksum_does_not_count_as_readable(self):
        result = diagnose(BytesIO(fixture(bad_checksum=True)), signed=False, verify_clear=True)
        self.assertEqual(result['checks'], {'rejected_checksum': 1})

    def test_clear_raw_and_compressed_members_are_candidates_only(self):
        raw = fixture([('s.ks', [(0, b'A')]), ('test.png', [(1, b'not actually PNG')]),
                       ('movie.mpg', [(0, b'ignored')])], zipped_index=True)
        result = diagnose(BytesIO(raw), signed=False, verify_clear=True)
        self.assertEqual(result['state'], 'checksum_only')
        self.assertEqual(result['checks'], {'art_checksum_ok': 1, 'text_checksum_ok': 1})
        self.assertEqual(result['payloads_checked'], 2)

    def test_sidecar_names_are_case_insensitive(self):
        with TemporaryDirectory() as tmp:
            src = Path(tmp) / 'data.xp3'
            src.write_bytes(fixture())
            for name in ('DATA.sig', 'DATA.XP3.SIG'):
                sig = src.with_name(name)
                sig.write_bytes(b'owned')
                self.assertEqual(check_path(src, verify_clear=True)['state'], 'metadata_only')
                sig.unlink()

    def test_unrecognized_index_does_not_touch_data(self):
        result = diagnose(BytesIO(b'not an XP3'), signed=False, verify_clear=True)
        self.assertEqual(result['state'], 'index_rejected')
        self.assertEqual(result['payloads_checked'], 0)


if __name__ == '__main__':
    unittest.main()
