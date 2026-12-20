"""Owned immutable-reader equivalence and source-coherence negatives."""
from dataclasses import replace
from io import BytesIO
import unittest

from plugins.vn_unity_container.seabed_2019_texture import SeaBed2019Bundle, UNITY
from plugins.vn_unity_container.seabed_snapshot_reader import sealed_nodes, ImmutableInput, MAX_CAPTURE
from plugins.vn_unity_container.bundle_textures import NodeStream, RangeReader
from plugins.vn_unity_container.circus_storage import CONFIG
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_unityfs import fixture


def owned():
    payload = bytes(range(256))*3
    raw = fixture([('CAB-owned',payload)],format_version=6,engine=UNITY,
                  metadata_method=3,block_method=3,chunk_size=4096)
    return raw,payload


class SeaBedImmutableReaderTests(unittest.TestCase):
    def test_snapshot_equals_uncached_native_nodes_and_reuses_identical_packed_bytes(self):
        raw,payload = owned()
        codec,source = SeaBed2019Bundle(),BytesIO(raw)
        index = codec.bundle.inspect(source,CONFIG)
        reader = RangeReader(source,codec.bundle,index)
        nodes = sealed_nodes(reader,index,codec.bundle)
        node = nodes['CAB-owned']
        self.assertEqual(node.read(128),payload[:128])
        private = node.reader
        proxy = private.codec
        block, = index.state.blocks
        first = proxy._read(private.source,block.physical,block.stored)
        second = proxy._read(private.source,block.physical,block.stored)
        self.assertIs(first,second)
        self.assertEqual(proxy.retained,block.stored)
        expected = NodeStream(reader,index.state.nodes[0])
        expected.seek(0)
        node.seek(0)
        self.assertEqual(node.read(len(payload)),expected.read(len(payload)))
        with self.assertRaises(GameAssetError):
            proxy._read(source,block.physical,block.stored)

    def test_source_mutation_after_capture_cannot_taint_private_bytes(self):
        raw,payload = owned()
        codec,source = SeaBed2019Bundle(),BytesIO(raw)
        index = codec.bundle.inspect(source,CONFIG)
        nodes = sealed_nodes(RangeReader(source,codec.bundle,index),index,codec.bundle)
        source.seek(0)
        source.write(b'changed')
        self.assertEqual(nodes['CAB-owned'].read(len(payload)),payload)
        with self.assertRaises(GameAssetError):
            codec.bundle.inspect(source,CONFIG)

    def test_transient_corrupt_capture_is_rejected_even_with_original_endpoints(self):
        class Transient(BytesIO):
            armed = False
            def read(self,count=-1):
                raw = super().read(count)
                if self.armed and raw:
                    self.armed = False
                    return bytes([raw[0]^128])+raw[1:]
                return raw
        raw,_ = owned()
        codec,source = SeaBed2019Bundle(),Transient(raw)
        index = codec.bundle.inspect(source,CONFIG)
        source.armed = True
        with self.assertRaises(GameAssetError) as error:
            sealed_nodes(RangeReader(source,codec.bundle,index),index,codec.bundle)
        self.assertEqual(error.exception.code,'conflict')
        self.assertEqual(source.getvalue(),raw)

    def test_stale_witness_size_and_read_bounds_refused(self):
        raw,_ = owned()
        codec,source = SeaBed2019Bundle(),BytesIO(raw)
        index = codec.bundle.inspect(source,CONFIG)
        for state in (replace(index.state,source_sha256=bytes(32)),replace(index.state,size=MAX_CAPTURE+1)):
            changed = replace(index,state=state)
            with self.assertRaises(GameAssetError):
                sealed_nodes(RangeReader(source,codec.bundle,changed),changed,codec.bundle)
        private = ImmutableInput(b'owned')
        private.seek(100)
        self.assertEqual(private.read(10),b'')
        self.assertEqual(private.tell(),100)
        with self.assertRaises(GameAssetError):private.read(65537)
        with self.assertRaises(GameAssetError):private.seek(-1)
        with self.assertRaises(GameAssetError):private.seek(0,True)
