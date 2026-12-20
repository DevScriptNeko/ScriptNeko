"""Owned RPA batch fixtures: equivalence, linear validation and tamper closure."""
from io import BytesIO
from contextlib import contextmanager
import unittest
from unittest.mock import patch

from plugins.vn_renpy_container.archive import (RPA3ArchiveCodec, RPA3Python2ArchiveCodec,
                                                VARIANT, PY2_VARIANT)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.plugins import PluginCodec
from scriptneko.sdk import GameAssetError
from scriptneko.sdk import PluginContext
from plugins.vn_renpy_container.plugin import setup
from tests.test_rewrite_renpy_container import fixture


class RpaBatchTests(unittest.TestCase):
    def setup_batch(self, codec_type=RPA3ArchiveCodec):
        files=[(f'owned/{n:04}.bin',('owned payload %d' % n).encode()) for n in range(90)]
        raw=fixture(files);source=BytesIO(raw);codec=codec_type()
        config={'variant':PY2_VARIANT if codec_type is RPA3Python2ArchiveCodec else VARIANT}
        registry=GameAssetRegistry();registry.register_archive_codec(codec)
        index=registry.inspect(codec.codec_id,source,config,version=codec.version)
        return files,source,codec,config,registry,index

    def test_batch_matches_single_members_without_quadratic_index_checks(self):
        for cls in (RPA3ArchiveCodec,RPA3Python2ArchiveCodec):
            files,source,codec,cfg,registry,index=self.setup_batch(cls)
            keys=tuple(m.key for m in reversed(index.members));received=[]
            with patch.object(codec,'_checked_data',wraps=codec._checked_data) as checked:
                registry.read_members(codec.codec_id,source,index,keys,
                    lambda member,body:received.append((member.name,body)),cfg,version=codec.version)
                self.assertEqual(checked.call_count,2)
            self.assertEqual(received,list(reversed(files)))

    def test_rejects_member_body_changed_by_callback(self):
        files,source,codec,cfg,registry,index=self.setup_batch()
        keys=tuple(m.key for m in index.members[:3]);calls=[]
        def consumer(member,body):
            calls.append(member.key)
            if len(calls)==1:
                source.seek(index.members[1].state.offset);source.write(b'X')
        with self.assertRaises(GameAssetError):
            registry.read_members(codec.codec_id,source,index,keys,consumer,cfg,version=codec.version)
        self.assertEqual(calls,[keys[0]])

    def test_rejects_previous_body_changed_after_its_output(self):
        files,source,codec,cfg,registry,index=self.setup_batch()
        keys=tuple(m.key for m in index.members[:2])
        def consumer(member,body):
            if member.key==keys[1]:
                source.seek(index.members[0].state.offset);source.write(b'X')
        with self.assertRaises(GameAssetError):
            registry.read_members(codec.codec_id,source,index,keys,consumer,cfg,version=codec.version)

    def test_rejects_public_index_mutation_in_consumer(self):
        files,source,codec,cfg,registry,index=self.setup_batch()
        key=index.members[0].key
        def consumer(member,body):
            object.__setattr__(index.members[-1].state,'offset',34)
        with self.assertRaises(GameAssetError):
            registry.read_members(codec.codec_id,source,index,(key,),consumer,cfg,version=codec.version)

    def test_rejects_native_index_mutation_in_consumer(self):
        files,source,codec,cfg,registry,index=self.setup_batch()
        key=index.members[0].key
        def consumer(member,body):
            source.seek(-1,2);last=source.read(1);source.seek(-1,2);source.write(bytes((last[0]^1,)))
        with self.assertRaises(GameAssetError):
            registry.read_members(codec.codec_id,source,index,(key,),consumer,cfg,version=codec.version)

    def test_bad_keys_fail_before_any_consumer(self):
        files,source,codec,cfg,registry,index=self.setup_batch();called=[]
        for keys in (('missing',),(index.members[0].key,index.members[0].key)):
            with self.subTest(keys=keys),self.assertRaises(GameAssetError):
                registry.read_members(codec.codec_id,source,index,keys,
                    lambda member,body:called.append(member),cfg,version=codec.version)
        self.assertEqual(called,[])

    def test_batch_through_lazy_plugin_bridge(self):
        files=[('owned/a',b'first'),('owned/b',b'second')]
        raw=fixture(files);context=PluginContext('vn_renpy_container');setup(context)
        class Manager:
            @contextmanager
            def operation(self,plugin_id,*,invocation):
                self_plugin='vn_renpy_container'
                if plugin_id!=self_plugin:raise AssertionError('unexpected plugin')
                yield context
        registry=GameAssetRegistry()
        registry.register_archive_codec(PluginCodec(Manager(),'vn_renpy_container',
                                                   'vn_renpy_container:rpa3','archive'))
        source=BytesIO(raw);cfg={'variant':VARIANT}
        index=registry.inspect('vn_renpy_container:rpa3',source,cfg,version='1.0.1')
        outputs=[]
        registry.read_members('vn_renpy_container:rpa3',source,index,
                              tuple(member.key for member in index.members),
                              lambda member,body:outputs.append((member.name,body)),cfg,version='1.0.1')
        self.assertEqual(outputs,files)


if __name__=='__main__':unittest.main()
