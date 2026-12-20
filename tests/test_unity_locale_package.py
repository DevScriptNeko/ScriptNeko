"""Owned Unity locale-gating and native preservation fixtures."""
from contextlib import ExitStack
from dataclasses import replace
from io import BytesIO
import struct
import unittest

from plugins.vn_unity_container.locale_package import LocaleSerializedPackage, VARIANT
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from plugins.vn_unity_container.yarn_textasset import YarnTextAsset, VARIANT as YARN
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, NativePackageContext
from tests.test_rewrite_unity_serialized import fixture

UNITY = '2020.3.49f1'
CONTEXT = NativePackageContext('en', 'pl')


def native(name, text):
    def field(value):
        raw = struct.pack('<i', len(value)) + value
        return raw + bytes((-len(raw)) % 4)
    csv = ('id,text,file,node,lineNumber\r\nline:abc,' + text + ',owned.yarn,Start,1\r\n').encode()
    return field(name.encode()) + field(csv)


class LocalePackageTests(unittest.TestCase):
    def setUp(self):
        self.eng = native('Owned scene (en-US)', 'Hello')
        self.fr = native('Owned scene (fr)', 'Bonjour')
        self.raw, _, _ = fixture([(1, 49, self.eng), (2, 49, self.fr), (3, 1, b'opaque')],
                                 version=22, unity_version=UNITY)
        self.cfg = {'variant': VARIANT, 'unity_version': UNITY, 'asset_file': 'data.assets',
                    'marker_file': 'edition.assets', 'members': ['class-49/path-p1.textasset']}
        self.sources = {'data.assets': BytesIO(self.raw), 'edition.assets': BytesIO(b'owned edition marker')}
        self.codec = LocaleSerializedPackage()
        self.registry = GameAssetRegistry(); self.registry.register_package_codec(self.codec)
        self.index = self.registry.inspect_package(self.codec.codec_id, self.sources, self.cfg,
                                                   context=CONTEXT, version=self.codec.version)

    def outputs(self): return {name: BytesIO() for name in self.sources}

    def test_context_and_native_label_are_enforced(self):
        self.assertEqual(len(self.index.members), 1)
        us = self.registry.inspect_package(self.codec.codec_id, self.sources, self.cfg,
                                           context=NativePackageContext('en-US', 'pl'), version=self.codec.version)
        self.assertEqual(len(us.members), 1)
        with self.assertRaises(GameAssetError):
            self.registry.inspect_package(self.codec.codec_id, self.sources, self.cfg,
                                          context=NativePackageContext('fr', 'pl'), version=self.codec.version)
        forged = dict(self.cfg, members=['class-49/path-p2.textasset'])
        with self.assertRaises(GameAssetError):
            self.registry.inspect_package(self.codec.codec_id, self.sources, forged,
                                          context=CONTEXT, version=self.codec.version)

    def test_noop_and_canonical_edit_preserve_other_locale_and_marker(self):
        outputs = self.outputs()
        self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index, {}, outputs,
                                      self.cfg, context=CONTEXT, version=self.codec.version)
        self.assertEqual(outputs['data.assets'].getvalue(), self.raw)
        self.assertEqual(outputs['edition.assets'].getvalue(), b'owned edition marker')
        adapter = YarnTextAsset(); cfg = {'variant': YARN, 'unity_version': UNITY}
        doc = adapter.parse(self.eng, cfg)
        changed = adapter.render(doc, {doc.units[0].key: 'A changed line'}, cfg)
        outputs = self.outputs()
        self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index,
                                      {self.index.members[0].key: BytesIO(changed)}, outputs,
                                      self.cfg, context=CONTEXT, version=self.codec.version)
        data = outputs['data.assets'].getvalue()
        native_codec = SerializedArchiveCodec()
        ncfg = {'variant': SERIALIZED, 'unity_version': UNITY}
        native_index = native_codec.inspect(BytesIO(data), ncfg)
        for member, expected in zip(native_index.members, (changed, self.fr, b'opaque'), strict=True):
            output = BytesIO(); native_codec.read_member(BytesIO(data), native_index, member.key, output, ncfg)
            self.assertEqual(output.getvalue(), expected)
        self.assertEqual(outputs['edition.assets'].getvalue(), b'owned edition marker')

    def test_rejects_changes_to_id_label_other_fields_or_context(self):
        key = self.index.members[0].key
        for invalid in (native('Owned scene (fr)', 'Hello'),
                        native('Owned scene (en-US)', 'Use {name}'),
                        self.eng.replace(b'line:abc', b'line:xyz')):
            with self.subTest(invalid=invalid), self.assertRaises(GameAssetError):
                self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index,
                                              {key: BytesIO(invalid)}, self.outputs(), self.cfg,
                                              context=CONTEXT, version=self.codec.version)
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index, {}, self.outputs(),
                                          self.cfg, context=NativePackageContext('en', 'de'), version=self.codec.version)

    def test_rejects_changed_marker_and_forged_snapshot(self):
        self.sources['edition.assets'].seek(2); self.sources['edition.assets'].write(b'X')
        with self.assertRaises(GameAssetError):
            self.registry.read_package_member(self.codec.codec_id, self.sources, self.index,
                                              self.index.members[0].key, BytesIO(), self.cfg,
                                              context=CONTEXT, version=self.codec.version)
        self.setUp()
        forged = replace(self.index, state=replace(self.index.state, marker_size=0))
        with self.assertRaises(GameAssetError):
            self.registry.read_package_member(self.codec.codec_id, self.sources, forged,
                                              forged.members[0].key, BytesIO(), self.cfg,
                                              context=CONTEXT, version=self.codec.version)

    def test_callback_mutation_is_detected_before_result_is_accepted(self):
        marker = self.sources['edition.assets']
        class MutatingOutput(BytesIO):
            def write(self, data):
                marker.seek(2); marker.write(b'X')
                return super().write(data)
        outputs = {'data.assets': MutatingOutput(), 'edition.assets': BytesIO()}
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index, {}, outputs,
                                          self.cfg, context=CONTEXT, version=self.codec.version)

    def test_rejects_aliases_and_unselected_member_keys(self):
        outputs = {'data.assets': self.sources['data.assets'], 'edition.assets': BytesIO()}
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index, {}, outputs,
                                          self.cfg, context=CONTEXT, version=self.codec.version)
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index,
                                          {'object-000001': BytesIO(self.fr)}, self.outputs(), self.cfg,
                                          context=CONTEXT, version=self.codec.version)


if __name__ == '__main__': unittest.main()
