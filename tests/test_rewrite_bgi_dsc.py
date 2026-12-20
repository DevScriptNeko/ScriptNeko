# SPDX-License-Identifier: GPL-3.0-only
"""Owned DSC1 Huffman/LZ fixtures; no game resource or external decoder."""
from dataclasses import replace
from io import BytesIO
import struct
import unittest
from unittest.mock import patch

from plugins.vn_bgi import dsc
from plugins.vn_bgi.dsc_archive import BgiArc20Dsc1Codec
from scriptneko.sdk import Cancellation, GameAssetError, PluginError
from tests.test_rewrite_bgi_cbg1 import own_archive

ARC={'variant':'arc20-dsc1-native-v1','name_encoding':'cp932'}


def fixture(stream, expanded, tokens, *, lengths=None, seed=0x12345678):
    lengths=bytes([8])*256+bytes(256)if lengths is None else bytes(lengths)
    table=bytearray();state=seed
    for value in lengths:
        product=20021*(state%65536)
        high=(20021*(state//65536)+346*state+product//65536)%65536
        state=(65536*high+product%65536+1)%2**32
        table.append((value+high)%256)
    header=dsc.MAGIC+struct.pack('<III',seed,expanded,tokens)+b'OWND'
    return header+table+stream


def bitbytes(bits):
    bits+='0'*((-len(bits))%8)
    return bytes(int(bits[n:n+8],2)for n in range(0,len(bits),8))


class DSCTests(unittest.TestCase):
    def test_literal_uniform_tree_exact_noop_and_changed_native_writer(self):
        for payload in (b'',b'Owned native scenario header',bytes(range(256))*4):
            raw=fixture(payload,len(payload),len(payload));snapshot=dsc.decode(raw)
            self.assertEqual(snapshot.data,payload);self.assertEqual(dsc.encode(snapshot,payload),raw)
            changed=payload+b'Owned appended text';native=dsc.encode(snapshot,changed)
            self.assertEqual(dsc.decode(native).data,changed)
            self.assertEqual(native[:20],raw[:20]);self.assertEqual(native[28:32],b'OWND')
        empty=dsc.encode(dsc.decode(fixture(b'Owned',5,5)),b'')
        self.assertEqual(dsc.decode(empty).data,b'')

    def test_sparse_one_bit_tree_and_partial_byte_alignment(self):
        lengths=bytearray(512);lengths[65]=lengths[66]=1
        raw=fixture(bitbytes('01001'),5,5,lengths=lengths)
        self.assertEqual(dsc.decode(raw).data,b'ABAAB')

    def test_long_codes_beyond_fast_lookup_include_depth32(self):
        for depth in (13,32):
            lengths=bytearray(512)
            for symbol in range(depth-1):lengths[symbol]=symbol+1
            lengths[depth-1]=lengths[depth]=depth
            bits='1'*depth+'1'*(depth-1)+'0'
            raw=fixture(bitbytes(bits),2,2,lengths=lengths)
            self.assertEqual(dsc.decode(raw).data,bytes((depth,depth-1)))

    def test_overlapping_maximum_length_lz_uses_prior_distance2(self):
        lengths=bytearray(512);lengths[65]=1;lengths[66]=lengths[511]=2
        raw=fixture(bitbytes('0'+'10'+'11'+'0'*12),259,3,lengths=lengths)
        self.assertEqual(dsc.decode(raw).data,(b'AB'*130)[:259])

    def test_invalid_lz_history_and_output_extents_refuse(self):
        lengths=bytearray(512);lengths[65]=1;lengths[66]=lengths[511]=2
        for bits,expected,tokens in (('11'+'0'*12,257,1),
                                     ('0'+'10'+'11'+'000000000001',259,3),
                                     ('0'+'10'+'11'+'0'*12,258,3)):
            with self.subTest(bits=bits),self.assertRaises(GameAssetError):
                dsc.decode(fixture(bitbytes(bits),expected,tokens,lengths=lengths))

    def test_incomplete_oversubscribed_empty_and_excessive_depth_trees_refuse(self):
        tables=[]
        for values in ((1,),(1,1,1),(2,2),(33,33),()):
            lengths=bytearray(512);lengths[:len(values)]=bytes(values);tables.append(lengths)
        for lengths in tables:
            with self.subTest(lengths=lengths[:4]),self.assertRaises(GameAssetError):
                dsc.decode(fixture(b'\0',1,1,lengths=lengths))

    def test_all_trailing_bits_and_alignment_bytes_are_bounded(self):
        lengths=bytearray(512);lengths[65]=lengths[66]=1
        raw=fixture(b'\0',1,1,lengths=lengths)
        for count in range(4):self.assertEqual(dsc.decode(raw+bytes(count)).data,b'A')
        for changed in (raw+bytes(4),raw[:-1]+b'\1',raw+b'\1'):
            with self.assertRaises(GameAssetError):dsc.decode(changed)

    def test_header_sizes_tokens_versions_and_truncation_refuse_before_expansion(self):
        raw=fixture(b'Owned',5,5)
        cases=[b'',raw[:31],raw[:543],raw[:544],b'BSE'+raw[3:]]
        for output,tokens in ((0,1),(1,0),(1,2),(100,99)):
            changed=bytearray(raw);struct.pack_into('<II',changed,20,output,tokens);cases.append(bytes(changed))
        for changed in cases:
            with self.subTest(size=len(changed)),self.assertRaises(GameAssetError):dsc.decode(changed)
        with patch.object(dsc,'MAX_EXPANDED',4),self.assertRaises(GameAssetError):dsc.decode(raw)

    def test_derived_snapshot_fields_and_immutable_input_types_are_checked(self):
        raw=fixture(b'Owned',5,5);snapshot=dsc.decode(raw)
        for forged in (replace(snapshot,data=b'Other'),replace(snapshot,token_count=True),
                       replace(snapshot,data=bytearray(snapshot.data)),replace(snapshot,raw=bytearray(raw))):
            with self.subTest(forged=type(forged.data)),self.assertRaises(GameAssetError):dsc.encode(forged,b'changed')
        with self.assertRaises(GameAssetError):dsc.decode(bytearray(raw))
        with self.assertRaises(GameAssetError):dsc.encode(snapshot,bytearray(b'changed'))

    def test_cancellation_prevents_and_interrupts_token_decoding(self):
        raw=fixture(b'Owned'*1024,5*1024,5*1024)
        with self.assertRaises(PluginError):dsc.decode(raw,Cancellation(lambda:True))
        checks=[]
        def cancelled():checks.append(None);return len(checks)>4
        with self.assertRaises(PluginError):dsc.decode(raw,Cancellation(cancelled))
        self.assertEqual(len(checks),5)

    def test_final_cancellation_callback_cannot_replace_canonical_writer_header(self):
        snapshot=dsc.decode(fixture(b'Owned',5,5));checks=[]
        class Callback:
            def check(self):
                checks.append(None)
                if len(checks)==5:object.__setattr__(snapshot,'raw',b'Forged caller alias')
        result=dsc.encode(snapshot,b'Changed',Callback())
        self.assertEqual(dsc.decode(result).data,b'Changed');self.assertTrue(result.startswith(dsc.MAGIC))

    def test_native_archive_route_keeps_stored_member_size_and_old_body(self):
        first=fixture(b'Owned',5,5);second=fixture(b'Other',5,5);changed=dsc.encode(dsc.decode(first),b'Changed')
        raw=own_archive([('first',first),('opaque',b'Owned opaque')]);codec=BgiArc20Dsc1Codec()
        source=BytesIO(raw);index=codec.inspect(source,ARC)
        self.assertEqual(index.members[0].size,len(first))
        sink=BytesIO();codec.read_member(source,index,index.members[0].key,sink,ARC);self.assertEqual(sink.getvalue(),first)
        opaque=BytesIO();codec.read_member(source,index,index.members[1].key,opaque,ARC)
        self.assertEqual(opaque.getvalue(),b'Owned opaque')
        refused=BytesIO()
        with self.assertRaises(GameAssetError):
            codec.rebuild(source,index,{index.members[1].key:BytesIO(changed)},refused,ARC)
        self.assertEqual(refused.getvalue(),b'')
        output=BytesIO();codec.rebuild(source,index,{index.members[0].key:BytesIO(changed)},output,ARC)
        updated=codec.inspect(BytesIO(output.getvalue()),ARC)
        self.assertEqual(updated.members[1],index.members[1])
        self.assertEqual(output.getvalue()[index.state.data_offset:len(raw)],raw[index.state.data_offset:])
        for wrong in (b'BSE 1.00'+bytes(600),b'CompressedBG___\0'+bytes(600),second[:15]+b'X'+second[16:]):
            with self.assertRaises(GameAssetError):codec._plain(BytesIO(wrong),0,len(wrong))

    def test_new_route_has_separate_identity_and_configuration(self):
        from plugins.vn_bgi.archive import BgiArc20Codec
        from plugins.vn_bgi.cbg_archive import BgiArc20Cbg1Codec
        self.assertNotIn(BgiArc20Dsc1Codec.codec_id,(BgiArc20Codec.codec_id,BgiArc20Cbg1Codec.codec_id))
        with self.assertRaises(GameAssetError):
            BgiArc20Dsc1Codec.validate_config({'variant':'arc20-raw-v1','name_encoding':'cp932'})


if __name__=='__main__':unittest.main()
