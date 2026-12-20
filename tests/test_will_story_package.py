# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from io import BytesIO
import json
from struct import pack
from unittest import TestCase

from scriptneko.sdk import GameAssetError, NativePackageContext
from scriptneko.game_assets import GameAssetRegistry
from plugins.vn_unity_container.will_story_package import WillStoryPackage, PREFIX, PRIMARY, FILES, VARIANT
from plugins.vn_unity_container.will_po import WillPo, VARIANT as PO
from test_rewrite_unity_serialized import fixture
from test_rewrite_unity_native_bundle import bundle


def textasset(name, value):
    raw = b''
    for field in (name.encode(), value.encode()):
        raw += pack('<I', len(field))+field
        raw += bytes(-len(raw) % 4)
    return raw


def source(offset, rows):
    objects = [(number, 49, textasset(name, body)) for number, (name, body) in enumerate(rows, 1)]
    objects.append((999, 1, b'owned opaque metadata'))
    serialized, _, _ = fixture(objects, unity_version='2017.4.5f1')
    return BytesIO(b'P'*offset+bundle([('CAB-owned', serialized)], method=3, version=6, engine='2017.4.5f1'))


class WillStoryPackageTests(TestCase):
    def setUp(self):
        po = ('msgid ""\nmsgstr ""\n\n'
              'msgctxt "STRINGS.DIALOG.CONTENT.OWNED"\nmsgid "opaque"\nmsgstr "Hello [wait]"\n\n'
              'msgctxt "STRINGS.DIALOG.CONTENT.0001_L1"\nmsgid "opaque2"\nmsgstr "Letter"\n\n')
        self.sources = {
            PRIMARY: source(174, [('strings.po', po)]),
            PREFIX+'data.bundle': source(420, [('DIALOG', json.dumps({'CONTENT': {'OWNED': {'PARAM1':'default','PARAM2':'owned'}}}))]),
            PREFIX+'leveldata-retail.bundle': source(237, [('0001', json.dumps({'LNAMECODE':'letter_actor','SENTENCE':{'L1':{'ID':'L1','CONTENT_ID':'0001_L1'}}}))]),
        }
        self.codec = WillStoryPackage()
        self.config = {'variant': VARIANT}
        self.context = NativePackageContext('en','pl')

    def document(self, sources, index):
        out=BytesIO()
        self.codec.read_member(sources,index,index.members[0].key,out,self.config,context=self.context)
        return WillPo().parse(out.getvalue(),{'variant':PO})

    def test_native_roles_and_real_host_write_only_export(self):
        index=self.codec.inspect(self.sources,self.config,context=self.context)
        doc=self.document(self.sources,index)
        self.assertEqual([u.speaker for u in doc.units],['owned','letter_actor'])
        target=WillPo().render(doc,{doc.units[0].key:'Longer owned [wait]text'},{'variant':PO})
        outputs={name:BytesIO() for name in FILES}
        registry=GameAssetRegistry();registry.register_package_codec(self.codec)
        registry.rebuild_package(self.codec.codec_id,self.sources,index,{index.members[0].key:BytesIO(target)},outputs,self.config,context=self.context,version='1.0.0')
        fresh=self.codec.inspect(outputs,self.config,context=self.context)
        after=self.document(outputs,fresh)
        self.assertEqual(after.units[0].source,'Longer owned [wait]text')
        self.assertEqual([u.speaker for u in after.units],['owned','letter_actor'])
        for name in set(FILES)-{PRIMARY}:
            self.assertEqual(outputs[name].getvalue(),self.sources[name].getvalue())
        self.assertEqual(outputs[PRIMARY].getvalue()[:174],b'P'*174)

    def test_noop_keeps_all_three_native_files_byte_identical(self):
        index=self.codec.inspect(self.sources,self.config,context=self.context)
        outputs={name:BytesIO() for name in FILES}
        self.codec.rebuild(self.sources,index,{},outputs,self.config,context=self.context)
        self.assertTrue(all(outputs[name].getvalue()==self.sources[name].getvalue() for name in FILES))

    def test_target_cannot_change_original_msgid_or_native_roles(self):
        index=self.codec.inspect(self.sources,self.config,context=self.context)
        doc=self.document(self.sources,index)
        for raw in (doc.raw.replace(b'msgid "opaque"',b'msgid "CHANGED"'),doc.raw.replace(b'letter_actor',b'OTHER_ACTOR_')):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(self.sources,index,{index.members[0].key:BytesIO(raw)},
                                   {name:BytesIO() for name in FILES},self.config,context=self.context)

    def test_changed_sidecar_and_forged_snapshot_are_rejected(self):
        index=self.codec.inspect(self.sources,self.config,context=self.context)
        forged=replace(index,state=replace(index.state,envelope=index.state.envelope+b'x'))
        with self.assertRaises(GameAssetError):
            self.document(self.sources,forged)
        name=PREFIX+'data.bundle';raw=self.sources[name].getvalue()
        self.sources[name]=BytesIO(b'Q'+raw[1:])
        with self.assertRaises(GameAssetError):
            self.document(self.sources,index)

    def test_cancellation_and_output_callbacks_cannot_redirect_native_cursors(self):
        expected = self.codec.facts(self.sources)
        sources = self.sources
        class Cancellation:
            def check(self):
                for stream in sources.values():
                    stream.seek(0)
        class Output(BytesIO):
            def write(self, value):
                amount = super().write(value)
                for stream in sources.values():
                    stream.seek(0)
                return amount
        self.codec = WillStoryPackage(Cancellation())
        self.assertEqual(self.codec.facts(self.sources), expected)
        index = self.codec.inspect(self.sources,self.config,context=self.context)
        outputs = {name: Output() for name in FILES}
        self.codec.rebuild(self.sources,index,{},outputs,self.config,context=self.context)
        self.assertTrue(all(outputs[name].getvalue()==self.sources[name].getvalue() for name in FILES))
