# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic GNOSIA catalogue requests only. No Unity or game installation required."""
from base64 import b64encode
import json
from struct import pack
import unittest

from plugins.vn_gnosia_tables import gnosia_catalog as g
from scriptneko.sdk import GameAssetError


def fixture(shared=False, **flags):
    addr = g.addr
    extra = bytearray()
    ids = []
    entries = bytearray(pack('<i', 2158))
    for n in range(19):
        token = f'{n + 1:032x}'
        ids.append(addr.PREFIX + f'owned{n}_{token}.bundle')
        options = dict(m_Hash=token, m_BundleName=f'{n + 101:032x}', m_BundleSize=100 + n,
                       m_Crc=n + 1, m_UseCrcForCachedBundles=True, m_ChunkedTransfer=False,
                       m_Timeout=0, m_RedirectLimit=-1, m_RetryCount=0)
        if not n:
            options.update(flags)
        value = json.dumps(options).encode('utf-16le')
        entries.extend(pack('<7i', n, 0, -1, 0, 0 if shared else len(extra), n, 0))
        extra.extend(g.TYPE_PREFIX + pack('<i', len(value)) + value)
    entries.extend(pack('<7i', 19, 1, -1, 0, -1, 19, 1) * (2158 - 19))
    provider = dict(m_Id=addr.PROVIDER, m_Data='',
                    m_ObjectType=dict(m_AssemblyName=addr.ASSEMBLY, m_ClassName=addr.PROVIDER))
    bundle = dict(m_ClassName='UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource',
                  m_AssemblyName=addr.ASSEMBLY)
    raw = json.dumps(dict(m_InternalIds=ids + ['plain'], m_InternalIdPrefixes=[],
                          m_ResourceProviderData=[provider], m_ProviderIds=[addr.PROVIDER, 'other'],
                          m_EntryDataString=b64encode(entries).decode('ascii'),
                          m_ExtraDataString=b64encode(extra).decode('ascii'),
                          m_resourceTypes=[bundle, {}])).encode()
    return g.Catalog(raw)


class GnosiaCatalogTests(unittest.TestCase):
    def test_exact_noop_and_targeted_changed_extent(self):
        source = fixture()
        targets = source.validate()
        first = next(iter(targets))
        self.assertEqual(source.update({}), source.raw)
        self.assertEqual(source.update({first: (1, 100)}), source.raw)
        changed = g.Catalog(source.update({first: (0xffffffff, 9999999)}))
        after = changed.validate()
        self.assertEqual((after[first].crc, after[first].size), (0xffffffff, 9999999))
        self.assertTrue(changed.extra.startswith(source.extra))
        self.assertEqual(changed.rows[1:], source.rows[1:])
        self.assertEqual(changed.rows[0][4], len(source.extra))
        self.assertEqual(changed.rows[0][:4], source.rows[0][:4])
        self.assertEqual(changed.rows[0][5:], source.rows[0][5:])
        for name in set(targets) - {first}:
            self.assertEqual(targets[name], after[name])

    def test_invalid_loaders_and_integrity_downgrades(self):
        for changes in (dict(m_Crc=0), dict(m_UseCrcForCachedBundles=False), dict(shared=True),
                        dict(m_ChunkedTransfer=True), dict(m_BundleSize=0), dict(m_BundleSize=True),
                        dict(m_Hash='f' * 32), dict(m_RetryCount=1), dict(extra=True)):
            with self.subTest(changes=changes), self.assertRaises(GameAssetError):
                fixture(**changes).validate()

    def test_rejects_bad_request_values_and_missing_pin(self):
        source = fixture()
        name = next(iter(source.validate()))
        for values in ((0, 100), (1, 0), (1 << 32, 1), (-1, 100), (True, 1), (12, -1)):
            with self.subTest(values=values), self.assertRaises(GameAssetError):
                source.update({name: values})
        with self.assertRaises(GameAssetError):
            source.update({'unknown.bundle': (20, 200)})
        with self.assertRaises(GameAssetError):
            g.validate_set(b'{}', b'', b'{}', b'0' * 32)

    def test_catalogue_marker(self):
        self.assertEqual(g.cache_digest(b'abc'), b'900150983cd24fb0d6963f7d28e17f72')
        for raw in (b'', b'UnityFS', b'[]', bytearray(50)):
            with self.subTest(length=len(raw)), self.assertRaises(GameAssetError):
                g.read_catalog(raw)
