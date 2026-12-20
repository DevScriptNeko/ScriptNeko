"""Owned XP3 fixtures: batch equivalence, bounded validation and hostile callbacks."""
from io import BytesIO
from contextlib import contextmanager
import unittest,zlib
from unittest.mock import patch
from plugins.vn_kirikiri.archive import XP3ArchiveCodec,VARIANT,CHAIN_VARIANT
from plugins.vn_kirikiri.plugin import setup
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.plugins import PluginCodec
from scriptneko.sdk import GameAssetError,PluginContext
from tests.test_rewrite_xp3 import fixture,chain_fixture

class XP3BatchTests(unittest.TestCase):
    def batch(self,chain=False):
        files=[(f'owned/{i:04}.bin',[(i%2, b'KKKKKK'+bytes([65+i%20]))]) for i in range(80)]
        raw=chain_fixture([files[:30],files[30:]], [False,True]) if chain else fixture(files,zipped_index=True)
        source=BytesIO(raw);codec=XP3ArchiveCodec();cfg={'variant':CHAIN_VARIANT if chain else VARIANT}
        registry=GameAssetRegistry();registry.register_archive_codec(codec)
        index=registry.inspect(codec.codec_id,source,cfg,version=codec.version)
        return files,source,codec,cfg,registry,index

    def test_equivalence_both_index_layouts_and_linear_validation(self):
        for chain in (False,True):
            files,source,codec,cfg,registry,index=self.batch(chain);actual=[]
            with patch.object(codec,'_checked',wraps=codec._checked) as checked:
                registry.read_members(codec.codec_id,source,index,tuple(m.key for m in reversed(index.members)),
                    lambda member,body:actual.append((member.name,body)),cfg,version=codec.version)
                self.assertEqual(checked.call_count,3)
            self.assertEqual(actual,[(name,segments[0][1]) for name,segments in reversed(files)])
            sink=BytesIO();codec.read_member(source,index,index.members[0].key,sink,cfg)
            self.assertEqual(sink.getvalue(),files[0][1][0][1])

    def test_changed_later_or_earlier_member_rejected(self):
        for earlier in (False,True):
            files,source,codec,cfg,registry,index=self.batch();keys=tuple(m.key for m in index.members[:3]);calls=[]
            def consume(member,body):
                calls.append(member.key)
                if (not earlier and len(calls)==1) or (earlier and len(calls)==2):
                    victim=index.members[0 if earlier else 2].state.segments[0]
                    source.seek(victim.offset);source.write(b'X')
            with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,keys,consume,cfg,version=codec.version)

    def test_equal_adler_modified_payload_still_refused(self):
        files,source,codec,cfg,registry,index=self.batch();keys=tuple(m.key for m in index.members[:3])
        before=b'KKKKKK';after=b'LILKKK'
        self.assertNotEqual(before,after);self.assertEqual(zlib.adler32(before),zlib.adler32(after))
        def consume(member,body):
            if member.key==keys[0]:
                seg=index.members[2].state.segments[0];source.seek(seg.offset);source.write(after)
        with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,keys,consume,cfg,version=codec.version)

    def test_changed_compressed_bytes_with_identical_payload_refused(self):
        files,source,codec,cfg,registry,index=self.batch();keys=tuple(m.key for m in index.members[:2])
        seg=index.members[1].state.segments[0];self.assertEqual(seg.method,1)
        source.seek(seg.offset);raw=source.read(seg.stored);self.assertEqual(raw[:2],b'\x78\x9c')
        altered=b'\x78\x01'+raw[2:];self.assertEqual(zlib.decompress(raw),zlib.decompress(altered))
        def consume(member,body):
            if member.key==keys[1]:source.seek(seg.offset);source.write(altered)
        with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,keys,consume,cfg,version=codec.version)

    def test_public_or_native_index_mutation_rejected(self):
        for native in (False,True):
            files,source,codec,cfg,registry,index=self.batch();key=index.members[0].key
            def consume(member,body):
                if native:source.seek(-1,2);a=source.read(1);source.seek(-1,2);source.write(bytes((a[0]^1,)))
                else:object.__setattr__(index.members[-1].state,'original',999)
            with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,(key,),consume,cfg,version=codec.version)

    def test_bad_keys_and_corrupt_payload_do_not_call_consumer(self):
        files,source,codec,cfg,registry,index=self.batch();calls=[];key=index.members[0].key
        for keys in (('not-a-key',),(key,key)):
            with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,keys,lambda *a:calls.append(a),cfg,version=codec.version)
        seg=index.members[0].state.segments[0];source.seek(seg.offset);source.write(b'X')
        with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,(key,),lambda *a:calls.append(a),cfg,version=codec.version)
        self.assertEqual(calls,[])

    def test_native_mutation_during_admission_rejected_before_any_consumer(self):
        files,source,codec,cfg,registry,index=self.batch();calls=[];key=index.members[0].key
        original=codec._batch_payload_digest
        def mutate_after_digest(stream,record):
            value=original(stream,record)
            seg=record.segments[0];source.seek(seg.offset);source.write(b'X')
            return value
        with patch.object(codec,'_batch_payload_digest',side_effect=mutate_after_digest):
            with self.assertRaises(GameAssetError):registry.read_members(codec.codec_id,source,index,(key,),lambda *a:calls.append(a),cfg,version=codec.version)
        self.assertEqual(calls,[])

    def test_config_changes_and_source_output_alias_are_refused(self):
        files,source,codec,cfg,registry,index=self.batch();keys=(index.members[0].key,)
        @contextmanager
        def changed_config(_):
            sink=BytesIO()
            yield sink
            cfg['variant']=CHAIN_VARIANT
        with self.assertRaises(GameAssetError):codec.read_members(source,index,keys,changed_config,cfg)
        cfg['variant']=VARIANT
        @contextmanager
        def alias(_):yield source
        with self.assertRaises(GameAssetError):codec.read_members(source,index,keys,alias,cfg)

    def test_lazy_plugin_bridge(self):
        files,source,codec,cfg,_,index=self.batch();context=PluginContext('vn_kirikiri');setup(context)
        class Manager:
            @contextmanager
            def operation(self,plugin_id,*,invocation):
                if plugin_id!='vn_kirikiri':raise AssertionError('unexpected plugin')
                yield context
        registry=GameAssetRegistry();registry.register_archive_codec(PluginCodec(Manager(),'vn_kirikiri',codec.codec_id,'archive'))
        index=registry.inspect(codec.codec_id,source,cfg,version=codec.version);received=[]
        registry.read_members(codec.codec_id,source,index,tuple(m.key for m in index.members),
            lambda m,b:received.append((m.name,b)),cfg,version=codec.version)
        self.assertEqual(received,[(name,segments[0][1]) for name,segments in files])

if __name__=='__main__':unittest.main()
