# SPDX-License-Identifier: GPL-3.0-only
"""Owned callback, file-alias and immutable-cache regressions for BGI."""
from collections.abc import Mapping
from io import BytesIO
from pathlib import Path
import sys
import tempfile
from threading import Barrier, Thread
import unittest
from unittest.mock import patch

from plugins.vn_bgi.archive import BgiArc20Codec
from plugins.vn_bgi.cbg_archive import BgiArc20Cbg1Codec
from plugins.vn_bgi import cbg1
from scriptneko.sdk import Cancellation, GameAssetError, PluginError
from tests.test_rewrite_bgi_cbg1 import ARC, own_archive, own_image

RAW_CONFIG={'variant':'arc20-raw-v1','name_encoding':'cp932'}


def cases():
    first=own_image(1,1,1,seed=1)[0]
    second=own_image(1,1,1,seed=2)[0]
    changed=own_image(1,1,1,seed=3)[0]
    return ((BgiArc20Cbg1Codec,ARC,first,second,changed),
            (BgiArc20Codec,RAW_CONFIG,b'AAAA',b'BBBB',b'Changed owned bytes'))


class BgiCallbackSafetyTests(unittest.TestCase):
    def test_read_captures_validated_extent_before_output_callback(self):
        for factory,config,first,second,_ in cases():
            with self.subTest(codec=factory.codec_id):
                raw=own_archive([('first',first),('second',second)])
                codec=factory();source=BytesIO(raw);index=codec.inspect(source,config)
                class Hostile(BytesIO):
                    def write(self,value):
                        if not value:
                            object.__setattr__(index.members[0].state,'offset',index.members[1].state.offset)
                        return super().write(value)
                sink=Hostile();codec.read_member(source,index,index.members[0].key,sink,config)
                self.assertEqual(sink.getvalue(),first)
                self.assertEqual(source.getvalue(),raw)

    def test_writer_captures_private_ordinal_before_replacement_mapping(self):
        for factory,config,first,second,changed in cases():
            with self.subTest(codec=factory.codec_id):
                raw=own_archive([('first',first),('second',second)])
                codec=factory();source=BytesIO(raw);index=codec.inspect(source,config);key=index.members[0].key
                class Hostile(Mapping):
                    def items(self):
                        object.__setattr__(index.members[0].state,'ordinal',1)
                        return [(key,BytesIO(changed))]
                    def __iter__(self):return iter((key,))
                    def __len__(self):return 1
                    def __getitem__(self,value):return BytesIO(changed)
                output=BytesIO();codec.rebuild(source,index,Hostile(),output,config)
                new=BytesIO(output.getvalue());updated=codec.inspect(new,config)
                values=[]
                for member in updated.members:
                    sink=BytesIO();codec.read_member(new,updated,member.key,sink,config);values.append(sink.getvalue())
                self.assertEqual(values,[changed,second])
                self.assertEqual(output.getvalue()[index.state.data_offset:len(raw)],raw[index.state.data_offset:])
                self.assertEqual(source.getvalue(),raw)

    def test_output_callback_cannot_mutate_the_private_writer_member_keys(self):
        first,second,changed=[own_image(1,1,1,seed=seed)[0]for seed in (1,2,3)]
        raw=own_archive([('first',first),('second',second)])
        codec=BgiArc20Cbg1Codec();index=codec.inspect(BytesIO(raw),ARC);key=index.members[0].key
        class Hostile(BytesIO):
            def write(self,value):
                object.__setattr__(index.members[0],'key',index.members[1].key)
                return super().write(value)
        output=Hostile();codec.rebuild(BytesIO(raw),index,{key:BytesIO(changed)},output,ARC)
        updated=codec.inspect(BytesIO(output.getvalue()),ARC)
        sink=BytesIO();codec.read_member(BytesIO(output.getvalue()),updated,updated.members[0].key,sink,ARC)
        self.assertEqual(sink.getvalue(),changed)

    def test_separately_opened_same_file_read_output_is_refused_without_write(self):
        native=own_image(1,1,1)[0];raw=own_archive([('owned',native)])
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-bgi-alias-')as directory:
            path=Path(directory)/'owned.arc';path.write_bytes(raw)
            with path.open('rb')as source,path.open('r+b')as output:
                codec=BgiArc20Cbg1Codec();index=codec.inspect(source,ARC)
                with self.assertRaises(GameAssetError):codec.read_member(source,index,index.members[0].key,output,ARC)
            self.assertEqual(path.read_bytes(),raw)

    def test_separately_opened_same_file_rebuild_output_is_refused_without_write(self):
        first,changed=[own_image(1,1,1,seed=seed)[0]for seed in (1,2)]
        raw=own_archive([('owned',first)])
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-bgi-rebuild-alias-')as directory:
            path=Path(directory)/'owned.arc';path.write_bytes(raw)
            with path.open('rb')as source,path.open('r+b')as output:
                codec=BgiArc20Cbg1Codec();index=codec.inspect(source,ARC)
                with self.assertRaises(GameAssetError):codec.rebuild(source,index,{index.members[0].key:BytesIO(changed)},output,ARC)
            self.assertEqual(path.read_bytes(),raw)

    def test_native_cache_has_fresh_snapshots_and_no_public_aliases(self):
        raw=own_image(1,1,1)[0];codec=cbg1.Cbg1ImageCodec();document=codec.decode(raw,cbg1.CONFIG)
        object.__setattr__(document.state,'width',True)
        with self.assertRaises(GameAssetError):codec.encode(document,{},cbg1.CONFIG)
        fresh=codec.decode(raw,cbg1.CONFIG)
        self.assertIsNot(fresh.state,document.state)
        self.assertIs(type(fresh.state.width),int)
        self.assertEqual(codec.encode(fresh,{},cbg1.CONFIG),raw)
        def immutable(value):
            self.assertIn(type(value),(tuple,int,bytes))
            if type(value)is tuple:
                for child in value:immutable(child)
        for key,value in codec._cache.items():
            self.assertIs(type(key),bytes);immutable(value)

    def test_native_cache_uses_complete_literal_source_and_two_entry_bound(self):
        codec=cbg1.Cbg1ImageCodec()
        originals=[own_image(1,1,1,seed=seed)[0]for seed in (1,2,3)]
        for raw in originals:codec.native(raw)
        self.assertEqual(len(codec._cache),2)
        self.assertNotIn(originals[0],codec._cache)
        damaged=bytearray(originals[-1]);damaged[44]^=1
        with self.assertRaises(GameAssetError):codec.native(bytes(damaged))
        self.assertEqual(codec.native(originals[-1]).raw,originals[-1])

    def test_concurrent_cache_commits_obey_one_entry_aggregate_budget(self):
        raws=[own_image(1,1,1,seed=seed)[0]for seed in (1,2,3,4)]
        probe=cbg1.Cbg1ImageCodec();probe.native(raws[0]);weight=probe._cache_bytes
        limit=weight+16;codec=cbg1.Cbg1ImageCodec();barrier=Barrier(4);errors=[];results=[];arrivals=[]
        source=Path(cbg1.__file__).read_text('utf-8').splitlines()
        injection=next(n for n,line in enumerate(source,1)if line.strip()=='if weight <= MAX_CACHE_BYTES:')
        def trace(frame,event,arg):
            if event=='line'and frame.f_code.co_filename==cbg1.__file__ and frame.f_lineno==injection:
                arrivals.append(True);barrier.wait(timeout=5)
            return trace
        def run(raw):
            sys.settrace(trace)
            try:results.append(codec.native(raw).raw)
            except BaseException as error:errors.append(repr(error))
            finally:sys.settrace(None)
        with patch.object(cbg1,'MAX_CACHE_BYTES',limit):
            threads=[Thread(target=run,args=(raw,))for raw in raws]
            for thread in threads:thread.start()
            for thread in threads:thread.join(10)
            self.assertFalse(any(thread.is_alive()for thread in threads))
            self.assertEqual(errors,[]);self.assertEqual(len(arrivals),4)
            self.assertEqual(set(results),set(raws))
            self.assertLessEqual(codec._cache_bytes,limit)
            self.assertEqual(codec._cache_bytes,sum(value[0]for value in codec._cache.values()))
            self.assertEqual(len(codec._cache),1)

    def test_cache_hit_still_honors_cancellation(self):
        raw=own_image(1,1,1)[0];codec=cbg1.Cbg1ImageCodec();codec.native(raw)
        codec.cancellation=Cancellation(lambda:True)
        with self.assertRaises(PluginError):codec.native(raw)


if __name__=='__main__':unittest.main()
