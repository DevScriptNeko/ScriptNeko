"""Synthetic locale package with duplicated IDs and unselected translations."""
from io import BytesIO
import unittest

from plugins.vn_unity_container.locale_bundle_package import LocaleBundledPackage, VARIANT
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from plugins.vn_unity_container.yarn_bundle import YarnBundleFormat, VARIANT as BUNDLE, pack, unpack
from plugins.vn_unity_container.yarn_textasset import YarnTextAsset, VARIANT as YARN
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, NativePackageContext
from tests.test_rewrite_unity_serialized import fixture
from tests.test_unity_locale_package import native, UNITY

CONTEXT = NativePackageContext('en', 'pl')


class LocaleBundlePackageTests(unittest.TestCase):
    def setUp(self):
        self.a = native('Scene A (en-US)', 'Hello')
        self.b = native('Scene B (en-US)', 'Hello')
        self.fr = native('Scene A (fr)', 'Bonjour')
        self.raw, _, _ = fixture([(1, 49, self.a), (2, 49, self.b), (3, 49, self.fr), (4, 1, b'opaque')],
                                 version=22, unity_version=UNITY)
        self.sources = {'data.assets': BytesIO(self.raw), 'edition.assets': BytesIO(b'owned marker')}
        self.cfg = {'variant': VARIANT, 'unity_version': UNITY, 'asset_file': 'data.assets',
                    'marker_file': 'edition.assets', 'members': ['class-49/path-p1.textasset', 'class-49/path-p2.textasset']}
        self.codec = LocaleBundledPackage(); self.registry = GameAssetRegistry()
        self.registry.register_package_codec(self.codec)
        self.index = self.registry.inspect_package(self.codec.codec_id, self.sources, self.cfg,
                                                   context=CONTEXT, version=self.codec.version)
        self.bundle_cfg = {'variant': BUNDLE, 'unity_version': UNITY}

    def outputs(self): return {name: BytesIO() for name in self.sources}

    def body(self):
        output = BytesIO()
        self.registry.read_package_member(self.codec.codec_id, self.sources, self.index,
                                          self.index.members[0].key, output, self.cfg,
                                          context=CONTEXT, version=self.codec.version)
        return output.getvalue()

    def test_one_virtual_document_and_wrong_locale_refused(self):
        self.assertEqual(len(self.index.members), 1)
        doc = YarnBundleFormat().parse(self.body(), self.bundle_cfg)
        self.assertEqual(len(doc.units), 1)
        self.assertEqual(len(doc.state.groups[0].occurrences), 2)
        with self.assertRaises(GameAssetError):
            self.registry.inspect_package(self.codec.codec_id, self.sources, self.cfg,
                                          context=NativePackageContext('fr', 'pl'), version=self.codec.version)

    def test_combined_edit_rebuilds_both_copies_and_preserves_french(self):
        adapter = YarnBundleFormat(); before = adapter.parse(self.body(), self.bundle_cfg)
        updated = adapter.render(before, {before.units[0].key: 'Shared translation'}, self.bundle_cfg)
        outputs = self.outputs()
        self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index,
                                      {self.index.members[0].key: BytesIO(updated)}, outputs,
                                      self.cfg, context=CONTEXT, version=self.codec.version)
        data = outputs['data.assets'].getvalue(); native_codec = SerializedArchiveCodec()
        native_cfg = {'variant': SERIALIZED, 'unity_version': UNITY}
        idx = native_codec.inspect(BytesIO(data), native_cfg)
        tcfg = {'variant': YARN, 'unity_version': UNITY}; text = YarnTextAsset()
        for position, member in enumerate(idx.members):
            sink = BytesIO(); native_codec.read_member(BytesIO(data), idx, member.key, sink, native_cfg)
            if position < 2:
                self.assertEqual(text.parse(sink.getvalue(), tcfg).units[0].source, 'Shared translation')
            else:
                self.assertEqual(sink.getvalue(), (self.fr, b'opaque')[position - 2])
        self.assertEqual(outputs['edition.assets'].getvalue(), b'owned marker')

    def test_noop_preserves_native_bytes(self):
        outputs = self.outputs()
        self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index, {}, outputs,
                                      self.cfg, context=CONTEXT, version=self.codec.version)
        self.assertEqual(outputs['data.assets'].getvalue(), self.raw)

    def test_rejects_partial_update_of_shared_id(self):
        entries = list(unpack(self.body()))
        text = YarnTextAsset(); cfg = {'variant': YARN, 'unity_version': UNITY}
        doc = text.parse(entries[0][1], cfg)
        entries[0] = (entries[0][0], text.render(doc, {doc.units[0].key: 'Only one copy'}, cfg))
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, self.sources, self.index,
                                          {self.index.members[0].key: BytesIO(pack(tuple(entries)))},
                                          self.outputs(), self.cfg, context=CONTEXT, version=self.codec.version)

    def test_rejects_replacement_changes_to_french_or_marker(self):
        bad = dict(self.cfg, members=['class-49/path-p3.textasset'])
        with self.assertRaises(GameAssetError):
            self.registry.inspect_package(self.codec.codec_id, self.sources, bad,
                                          context=CONTEXT, version=self.codec.version)
        self.sources['edition.assets'].seek(0); self.sources['edition.assets'].write(b'X')
        with self.assertRaises(GameAssetError): self.body()


if __name__ == '__main__': unittest.main()
