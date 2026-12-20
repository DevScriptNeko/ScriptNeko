# SPDX-License-Identifier: GPL-3.0-only
"""Regression tests for local Unity catalogue hashes, using synthetic data only."""
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from zlib import crc32

from plugins.vn_unity_container import pack_catalog as catalog
from scriptneko.sdk import GameAssetError


class LocalCatalogHashTests(TestCase):
    def measure(self, payloads, order, *, prefix=b'', suffix=b'', overlap=False):
        # The archive reader has already validated each member. Construct the
        # directory in logical order, independently of physical storage.
        body = bytearray(prefix)
        offsets = {}
        for i in order:
            offsets[i] = len(body)
            body += payloads[i]
        body += suffix
        if overlap:
            offsets[1] -= 1
        cab = 'CAB-' + '0' * 32
        names = ('', '.resS', '.resource')
        members = []
        for i, payload in enumerate(payloads):
            state = SimpleNamespace(offset=offsets[i], size=len(payload), flags=0 if i else 4)
            members.append(SimpleNamespace(name=cab + names[i], state=state, size=len(payload)))
        reader = SimpleNamespace(state=SimpleNamespace(expanded=len(body)),
                                 read=lambda start, count: bytes(body[start:start + count]))
        file = BytesIO(b'compressed input')
        file.seek(4)
        filename = {1: min(catalog.SINGLE), 2: '0' * 32 + '.bundle', 3: min(catalog.TRIPLE)}[len(payloads)]
        with patch.object(catalog, 'TextArchive') as archive, patch.object(catalog, 'RangeReader', return_value=reader):
            archive.return_value.bundle.inspect.return_value.members = members
            serial = archive.return_value.inner.inspect.return_value
            serial.state.data_offset = 4
            serial.members = [SimpleNamespace(state=SimpleNamespace(relative_offset=1))]
            try:
                options, shape = catalog._native(filename, file)
            finally:
                self.assertEqual(file.tell(), 4)
        self.assertEqual(shape, (cab, 1))
        self.assertEqual(options['m_Crc'], crc32(body))
        self.assertEqual(options['m_BundleSize'], len(file.getvalue()))
        # The 5-byte serialized header is covered by CRC only. Each logical
        # node starts a fresh sequence of 4096-byte content hash inputs.
        logical = (payloads[0][5:], *payloads[1:])
        def digest(data, width):
            return catalog.append_hash(data[i:i+width] for i in range(0, len(data), width))
        expected = catalog.append_hash(digest(v, 4096) for v in logical)
        self.assertEqual(options['m_Hash'], digest(expected, 4).hex())
        return options

    def test_append_order_does_not_change_logical_identity(self):
        data = (b'HEAD!' + b'c'*4097, b's'*65539, b'a'*4133)
        for size in (1, 2, 3):
            members = data[:size]
            stock = self.measure(members, range(size))
            for moved in range(size):
                with self.subTest(count=size, moved=moved):
                    order = [i for i in range(size) if i != moved] + [moved]
                    revision = self.measure(members, order, prefix=b'previous data')
                    self.assertNotEqual(stock['m_Crc'], revision['m_Crc'])
                    self.assertEqual(stock['m_Hash'], revision['m_Hash'])

    def test_header_only_change_preserves_content_hash(self):
        a = self.measure((b'HEAD!content',), [0])
        b = self.measure((b'OTHERcontent',), [0])
        self.assertNotEqual(a['m_Crc'], b['m_Crc'])
        self.assertEqual(a['m_Hash'], b['m_Hash'])

    def test_overlap_empty_node_and_unaccounted_tail_fail(self):
        for size, kwargs in ((16, {'overlap': True}), (0, {}), (16, {'suffix': b'unaccounted'})):
            with self.subTest(options=kwargs), self.assertRaises(GameAssetError):
                self.measure((b'HEAD!data', b'R'*size), [0, 1], **kwargs)

