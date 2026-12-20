# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest import TestCase

from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec
from plugins.vn_unity_container.offset_archive import OffsetArchive
from scriptneko.sdk import GameAssetError
from test_rewrite_unity_native_bundle import bundle


class Wrapped(OffsetArchive):
    codec_id = 'owned:offset'
    variant = 'owned-offset-v1'


class Aligned(Wrapped):
    padding_alignment = 4


class WriteOnly(BytesIO):
    def read(self, *args):
        raise AssertionError('SDK output is write-only')


class OffsetUnityArchiveTests(TestCase):
    def setUp(self):
        self.native = bundle([('owned', b'owned text'), ('opaque', b'leave unchanged')], method=3)
        self.prefix = b'Owned synthetic prefix.'
        self.config = {'variant': Wrapped.variant, 'offset': len(self.prefix)}

    def codec(self, cls=Wrapped):
        leaf = PlainUnityFSArchiveCodec()
        return cls(leaf, {'variant': leaf.variant})

    def test_prefix_and_opaque_bytes_survive_growing_member_export(self):
        codec = self.codec()
        raw = self.prefix + self.native
        index = codec.inspect(BytesIO(raw), self.config)
        output = BytesIO()
        codec.rebuild(BytesIO(raw), index, {}, output, self.config)
        self.assertEqual(output.getvalue(), raw)
        changed = BytesIO()
        codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(b'longer owned replacement')},
                      changed, self.config)
        self.assertTrue(changed.getvalue().startswith(self.prefix))
        fresh = codec.inspect(BytesIO(changed.getvalue()), self.config)
        stream = BytesIO()
        codec.read_member(BytesIO(changed.getvalue()), fresh, fresh.members[0].key, stream, self.config)
        self.assertEqual(stream.getvalue(), b'longer owned replacement')
        opaque = BytesIO()
        codec.read_member(BytesIO(changed.getvalue()), fresh, fresh.members[1].key, opaque, self.config)
        self.assertEqual(opaque.getvalue(), b'leave unchanged')

    def test_four_byte_zero_padding_closes_output_after_growth(self):
        codec = self.codec(Aligned)
        raw = self.prefix + self.native
        raw += bytes(-len(raw) % 4)
        index = codec.inspect(BytesIO(raw), self.config)
        out = BytesIO()
        codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(b'different')}, out, self.config)
        self.assertEqual(len(out.getvalue()) % 4, 0)
        codec.inspect(BytesIO(out.getvalue()), self.config)
        with self.assertRaises(GameAssetError):
            codec.inspect(BytesIO(raw + b'\0'), self.config)

    def test_payload_change_without_directory_change_is_detected(self):
        codec = self.codec()
        raw = self.prefix + self.native
        source = BytesIO(raw)
        index = codec.inspect(source, self.config)
        position = raw.index(b'owned text')
        source.seek(position)
        source.write(b'OWNED text')
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, BytesIO(), self.config)

    def test_wrong_offset_and_alias_are_rejected(self):
        codec = self.codec()
        source = BytesIO(self.prefix + self.native)
        with self.assertRaises(GameAssetError):
            codec.inspect(source, dict(self.config, offset=2))
        index = codec.inspect(source, self.config)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {}, source, self.config)

    def test_rebuild_validates_private_native_result_with_write_only_destination(self):
        codec = self.codec()
        source = BytesIO(self.prefix + self.native)
        index = codec.inspect(source, self.config)
        output = WriteOnly()
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b'new owned body')}, output, self.config)
        fresh_source = BytesIO(output.getvalue())
        fresh = codec.inspect(fresh_source, self.config)
        body = BytesIO()
        codec.read_member(fresh_source, fresh, fresh.members[0].key, body, self.config)
        self.assertEqual(body.getvalue(), b'new owned body')
