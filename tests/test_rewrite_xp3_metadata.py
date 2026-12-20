# SPDX-License-Identifier: GPL-3.0-only
"""Inventory-only terminal-name framing; owned fixtures, no game data."""
from io import BytesIO
import struct
import unittest
import zlib

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, MAGIC, VARIANT, XP3ArchiveCodec
from scriptneko.sdk import Cancellation, GameAssetError, PluginError


def chunk(tag, data):
    return tag + struct.pack('<Q', len(data)) + data


def fixture(tail=b'\0\0', *, flags=(0, 0x80000000), compressed=False, chain=False):
    body=b'Owned native resource bytes'
    payload=MAGIC+bytes(8)+body
    records=[]
    for ordinal, flag in enumerate(flags):
        name=('owned-'+str(ordinal)+'.bin').encode('utf-16-le')
        info=struct.pack('<IQQH',flag,len(body),len(body),len(name)//2)+name+tail
        segm=struct.pack('<IQQQ',0,19,len(body),len(body))
        record=chunk(b'info',info)+chunk(b'segm',segm)+chunk(b'adlr',struct.pack('<I',zlib.adler32(body)))
        records.append(chunk(b'File',record))
    directory=b''.join(records)
    encoded=zlib.compress(directory) if compressed else directory
    block=(b'\1'+struct.pack('<QQ',len(encoded),len(directory)) if compressed
           else b'\0'+struct.pack('<Q',len(encoded)))+encoded
    start=len(payload)
    if chain:
        block=b'\x80'+bytes(8)+struct.pack('<Q',start+17)+block
    return payload[:11]+struct.pack('<Q',start)+payload[19:]+block


class NoPayload(BytesIO):
    def __init__(self, raw):
        super().__init__(raw)
        self.index_start=struct.unpack_from('<Q',raw,11)[0]
        self.reads=[]

    def read(self, count=-1):
        position=self.tell();self.reads.append((position,count))
        if count<0 or position<self.index_start and position+count>19:
            raise AssertionError('Inventory attempted to read member payload')
        return super().read(count)


class XP3MetadataNameTests(unittest.TestCase):
    def test_exact_terminal_nul_reports_protection_for_all_index_encodings(self):
        for compressed in (False,True):
            for chain in (False,True):
                with self.subTest(compressed=compressed,chain=chain):
                    source=NoPayload(fixture(compressed=compressed,chain=chain))
                    summary=XP3ArchiveCodec().metadata_summary(source)
                    self.assertEqual(summary['info_flags'],{'0x00000000':1,'0x80000000':1})
                    self.assertEqual(summary['protected_members'],1)
                    self.assertEqual(summary['terminal_nul_name_members'],2)
                    self.assertFalse(summary['payload_read'])
                    self.assertNotIn('names',summary)

    def test_ordinary_metadata_still_has_no_terminal_nul_count(self):
        summary=XP3ArchiveCodec().metadata_summary(NoPayload(fixture(tail=b'')))
        self.assertEqual(summary['terminal_nul_name_members'],0)
        self.assertEqual(summary['protected_members'],1)

    def test_foreign_nonterminal_truncated_and_double_tail_refused(self):
        cases={'foreign':b'x\0','nonterminal':b'\0\0x\0','truncated':b'\0','double':b'\0\0\0\0'}
        for name,tail in cases.items():
            with self.subTest(name=name),self.assertRaises(GameAssetError) as raised:
                XP3ArchiveCodec().metadata_summary(NoPayload(fixture(tail)))
            self.assertEqual(raised.exception.code,'variant')

    def test_inventory_acceptance_does_not_create_editable_variant(self):
        raw=fixture(flags=(0,))
        codec=XP3ArchiveCodec()
        self.assertEqual(codec.metadata_summary(NoPayload(raw))['protected_members'],0)
        for variant in (VARIANT,CHAIN_VARIANT):
            with self.subTest(variant=variant),self.assertRaises(GameAssetError) as raised:
                codec.inspect(NoPayload(raw),{'variant':variant})
            self.assertEqual(raised.exception.code,'variant')

    def test_existing_index_cannot_read_or_rebuild_terminal_variant(self):
        codec=XP3ArchiveCodec();config={'variant':VARIANT}
        index=codec.inspect(BytesIO(fixture(tail=b'',flags=(0,))),config)
        for operation in ('read','rebuild'):
            output=BytesIO()
            with self.subTest(operation=operation),self.assertRaises(GameAssetError):
                if operation=='read':
                    codec.read_member(NoPayload(fixture(flags=(0,))),index,index.members[0].key,output,config)
                else:
                    codec.rebuild(NoPayload(fixture(flags=(0,))),index,{},output,config)
            self.assertEqual(output.getvalue(),b'')

    def test_cancellation_prevents_and_interrupts_metadata_inventory(self):
        source=NoPayload(fixture())
        with self.assertRaises(PluginError):
            XP3ArchiveCodec(Cancellation(lambda:True)).metadata_summary(source)
        self.assertEqual(source.reads,[])
        checks=[]
        def cancelled():
            checks.append(None)
            return len(checks)>20
        with self.assertRaises(PluginError):
            XP3ArchiveCodec(Cancellation(cancelled)).metadata_summary(NoPayload(fixture(flags=(0,)*40)))
        self.assertGreater(len(checks),20)


if __name__=='__main__':
    unittest.main()
