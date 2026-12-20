"""Synthetic streaming-preservation research, no game resources."""
from io import BytesIO
import unittest
from tests.test_rewrite_unity_serialized import fixture, texture
from plugins.vn_unity_container.texture import RawTextureCodec,VARIANT as IMAGE,describe
from plugins.vn_unity_container.texture_package import VARIANT as PACKAGE
from plugins.vn_unity_container.serialized import SerializedArchiveCodec,VARIANT as SERIALIZED
from scriptneko.sdk import NativePackageContext,GameAssetError,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.unbound_stream_package import StreamPreservingPackage

VERSION='2020.3.31f1'; ASSET='owned.assets'; RESOURCE='owned.resS'
CONFIG={'variant':PACKAGE,'unity_version':VERSION,'asset_file':ASSET,'resource_files':[RESOURCE]}
CTX=NativePackageContext('en','pl')


class StreamPreservationTests(unittest.TestCase):
    def setUp(self):
        pixels=bytes(range(32))
        first=texture(streamed=True,resource=RESOURCE,offset=3,unity_version=VERSION,pixels=pixels[:16])
        second=texture(streamed=True,resource=RESOURCE,offset=19,unity_version=VERSION,pixels=pixels[16:])
        self.asset,_,_=fixture([(1,28,first),(2,28,second),(3,1,b'opaque')],version=22,unity_version=VERSION)
        self.resource=b'GAP'+pixels+b'owned tail'
        self.codec=StreamPreservingPackage();self.sources={ASSET:BytesIO(self.asset),RESOURCE:BytesIO(self.resource)}
        self.index=self.codec.inspect(self.sources,CONFIG,context=CTX)

    def test_noop_and_multiple_edits_keep_streams(self):
        outputs={ASSET:BytesIO(),RESOURCE:BytesIO()}
        self.codec.rebuild(self.sources,self.index,{},outputs,CONFIG,context=CTX)
        self.assertEqual(outputs[ASSET].getvalue(),self.asset);self.assertEqual(outputs[RESOURCE].getvalue(),self.resource)
        image=RawTextureCodec();icfg={'variant':IMAGE,'unity_version':VERSION};edits={}
        for member in self.index.members:
            sink=BytesIO();self.codec.read_member(self.sources,self.index,member.key,sink,CONFIG,context=CTX)
            doc=image.decode(sink.getvalue(),icfg);frame=doc.frames[0];w,h,pixels=decode_png_rgba(frame.png)
            changed=bytearray(pixels);changed[0]^=1
            edits[member.key]=BytesIO(image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,bytes(changed))},icfg))
        outputs={ASSET:BytesIO(),RESOURCE:BytesIO()};self.codec.rebuild(self.sources,self.index,edits,outputs,CONFIG,context=CTX)
        self.assertTrue(outputs[RESOURCE].getvalue().startswith(self.resource))
        native=SerializedArchiveCodec();ncfg={'variant':SERIALIZED,'unity_version':VERSION}
        before=native.inspect(BytesIO(self.asset),ncfg);after=native.inspect(BytesIO(outputs[ASSET].getvalue()),ncfg)
        ranges=[]
        for original,revised in zip(before.members[:2],after.members[:2],strict=True):
            source=BytesIO(self.asset);out=BytesIO(outputs[ASSET].getvalue());a=BytesIO();b=BytesIO()
            native.read_member(source,before,original.key,a,ncfg);native.read_member(out,after,revised.key,b,ncfg)
            left,right=describe(a.getvalue(),VERSION,original.size),describe(b.getvalue(),VERSION,revised.size)
            self.assertEqual(left.stream_path,right.stream_path);self.assertTrue(right.stream_path)
            self.assertGreaterEqual(right.stream_offset,len(self.resource))
            ranges.append((right.stream_offset,right.stream_offset+right.byte_count))
            self.assertEqual((left.width,left.height,left.native_format),(right.width,right.height,right.native_format))
        self.assertLessEqual(ranges[0][1],ranges[1][0])

    def test_modified_descriptor_rejected(self):
        member=self.index.members[0];sink=BytesIO();self.codec.read_member(self.sources,self.index,member.key,sink,CONFIG,context=CTX)
        bad=bytearray(sink.getvalue());bad[0]^=1
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.sources,self.index,{member.key:BytesIO(bad)},
                               {ASSET:BytesIO(),RESOURCE:BytesIO()},CONFIG,context=CTX)

    def test_overlapping_original_stream_ranges_are_rejected(self):
        pixels=bytes(range(16))
        image=texture(streamed=True,resource=RESOURCE,offset=3,unity_version=VERSION,pixels=pixels)
        asset,_,_=fixture([(1,28,image),(2,28,image)],version=22,unity_version=VERSION)
        with self.assertRaises(GameAssetError) as caught:
            self.codec.inspect({ASSET:BytesIO(asset),RESOURCE:BytesIO(b'GAP'+pixels)},CONFIG,context=CTX)
        self.assertEqual(caught.exception.code,'overlap')

    def test_overlap_with_uneditable_texture_is_rejected(self):
        pixels=bytes(range(16))
        image=texture(streamed=True,resource=RESOURCE,offset=3,unity_version=VERSION,pixels=pixels)
        # The second object has an opaque non-zero suffix, so the inner codec
        # refuses to expose it. Its stream range must still be considered.
        asset,_,_=fixture([(1,28,image),(2,28,image+b'\1')],version=22,unity_version=VERSION)
        with self.assertRaises(GameAssetError) as caught:
            self.codec.inspect({ASSET:BytesIO(asset),RESOURCE:BytesIO(b'GAP'+pixels)},CONFIG,context=CTX)
        self.assertEqual(caught.exception.code,'overlap')

    def test_unclassified_nonmatching_texture_is_refused(self):
        empty=texture(width=0,height=0,pixels=b'',unity_version=VERSION)
        asset,_,_=fixture([(1,28,empty)],version=22,unity_version=VERSION)
        with self.assertRaises(GameAssetError) as caught:
            self.codec.inspect({ASSET:BytesIO(asset),RESOURCE:BytesIO(b'owned')},CONFIG,context=CTX)
        self.assertEqual(caught.exception.code,'variant')

    def test_unknown_large_object_is_not_read_in_full(self):
        from unittest.mock import patch
        empty=texture(width=0,height=0,pixels=b'',unity_version=VERSION)+bytes(200000)
        asset,_,_=fixture([(1,28,empty)],version=22,unity_version=VERSION)
        original=self.codec.serialized.read
        with patch.object(self.codec.serialized,'read',wraps=original) as reader:
            with self.assertRaises(GameAssetError):
                self.codec.inspect({ASSET:BytesIO(asset),RESOURCE:BytesIO(b'owned')},CONFIG,context=CTX)
        self.assertFalse(any(len(call.args)>=3 and call.args[2]==len(empty) for call in reader.call_args_list))


if __name__=='__main__':unittest.main()
