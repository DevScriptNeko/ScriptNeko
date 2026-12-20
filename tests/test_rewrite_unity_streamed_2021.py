# SPDX-License-Identifier: GPL-3.0-only
"""Owned exact2021 fixtures only; this suite never opens retained game bytes."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
import struct
import tempfile
import unittest

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.texture import FORMATS, describe
from test_rewrite_unity_serialized import fixture, texture
from test_rewrite_unityfs import fixture as bundle_fixture
from plugins.vn_unity_container.streamed_2021 import (Streamed2021BundleCodec, Streamed2021ImageCodec,
    ENGINE, VARIANT, IMAGE_VARIANT, captured, MAX_SOURCE)


CONFIG = {'variant': VARIANT, 'unity_version': ENGINE,
          'asset_file': 'owned.assets', 'resource_file': 'owned.resS'}
IMAGE_CONFIG = {'variant': IMAGE_VARIANT, 'unity_version': ENGINE}


def owned(native_format=4, mip_count=1, *, native_tail=b'', opaque_digest=bytes(16)):
    width, height = 4, 2
    size = sum(max(1, width >> n) * max(1, height >> n) * FORMATS[native_format]
               for n in range(mip_count))
    pixels = bytes(n % 256 for n in range(size))
    native = bytearray(texture(native_format=native_format, width=width, height=height,
        pixels=pixels, streamed=True, resource='owned.resS', unity_version=ENGINE))
    name_size = struct.unpack_from('<I', native)[0]
    fields = (4 + name_size + 3) & ~3
    fields = (fields + 6 + 3) & ~3
    struct.pack_into('<i', native, fields + 20, mip_count)
    native = bytes(native) + native_tail
    asset, records, start = fixture([(1, 28, native), (2, 28, native),
        (3, 49, b'Owned nonimage text object with bytes\x00\xff')],
        version=22, unity_version=ENGINE)
    resource = b'GAP' + pixels + b'Owned shared resource suffix\x00\xff'
    raw = bundle_fixture([('owned.assets', asset), ('owned.resS', resource),
        ('opaque.node', b'Owned complete opaque outer node\x00\xff')],
        format_version=8, engine=ENGINE, chunk_size=257, digest=opaque_digest,
        node_flags={0:4, 1:0, 2:0}, extra_flags=0x200)
    return raw, asset, resource, native


def projection(codec, source, index, key, config=CONFIG):
    out = BytesIO(); codec.read_member(source, index, key, out, dict(config))
    return out.getvalue()


def edited(image, envelope, frame_number=0):
    document = image.decode(envelope, dict(IMAGE_CONFIG))
    frame = document.frames[frame_number]
    width, height, pixels = decode_png_rgba(frame.png)
    channel = 3 if document.state.layout.native_format == 1 else 0
    rgba = bytearray(pixels); rgba[channel] ^= 1
    png = encode_rgba_png(width, height, bytes(rgba))
    return image.encode(document, {frame.frame_id: png}, dict(IMAGE_CONFIG)), png


class Stream2021Tests(unittest.TestCase):
    def setup_owned(self, **kwargs):
        raw, asset, resource, native = owned(**kwargs)
        codec, image, source = Streamed2021BundleCodec(), Streamed2021ImageCodec(), BytesIO(raw)
        index = codec.inspect(source, dict(CONFIG))
        return codec, image, source, index, raw, asset, resource, native

    def test_all_raw_channels_three_mips_equal_and_changed_native_preservation(self):
        for family in FORMATS:
            with self.subTest(family=family):
                codec, image, source, index, raw, asset, resource, native = self.setup_owned(native_format=family, mip_count=3)
                self.assertEqual(len(index.members), 2)
                envelopes = {m.key: projection(codec, source, index, m.key) for m in index.members}
                docs = [image.decode(value, dict(IMAGE_CONFIG)) for value in envelopes.values()]
                self.assertEqual([len(d.frames) for d in docs], [3,3])
                for d in docs:
                    self.assertEqual(image.encode(d, {}, dict(IMAGE_CONFIG)), d.raw)
                    self.assertEqual(image.encode(d, {f.frame_id:f.png for f in d.frames}, dict(IMAGE_CONFIG)), d.raw)
                for targets in ({}, {k:BytesIO(v) for k,v in envelopes.items()}):
                    out = BytesIO(); codec.rebuild(source, index, targets, out, dict(CONFIG))
                    self.assertEqual(out.getvalue(), raw)
                selected = index.members[0]
                target, png = edited(image, envelopes[selected.key], 1)
                out = BytesIO(); codec.rebuild(source, index, {selected.key:BytesIO(target)}, out, dict(CONFIG))
                built = out.getvalue(); self.assertNotEqual(built, raw)
                fresh = codec.inspect(BytesIO(built), dict(CONFIG))
                actual = projection(codec, BytesIO(built), fresh, selected.key)
                self.assertEqual(actual, target)
                self.assertEqual(image.decode(actual, dict(IMAGE_CONFIG)).frames[1].png, png)
                self.assertEqual(projection(codec, BytesIO(built), fresh, index.members[1].key), envelopes[index.members[1].key])
                _outer, a, p, streams, _ = codec.inputs(built, CONFIG)
                native_after = codec.freeze(streams[a.name]); resource_after = codec.freeze(streams[p.name])
                self.assertTrue(resource_after.startswith(resource))
                self.assertEqual(native_after[index.state.texture_index.state.asset_index.state.data_offset:len(asset)],
                                 asset[index.state.texture_index.state.asset_index.state.data_offset:])
                rec = fresh.state.texture_index.state.asset_index.member(selected.state.object_key)
                start = fresh.state.texture_index.state.asset_index.state.data_offset + rec.state.relative_offset
                descriptor = native_after[start:start+rec.size]
                layout = describe(descriptor, ENGINE, len(descriptor))
                self.assertEqual(layout.stream_path, 'owned.resS')
                expected = bytearray(native); struct.pack_into('<Q', expected, layout.pixel_offset, layout.stream_offset)
                self.assertEqual(descriptor, bytes(expected))
                self.assertEqual(len(descriptor), len(native))
                self.assertEqual(layout.stream_offset % 16, 0)
                self.assertEqual(source.getvalue(), raw)

    def test_multiple_targets_have_separate_appends_and_shared_old_ranges_survive(self):
        codec, image, source, index, raw, _a, resource, _n = self.setup_owned()
        targets = {m.key:BytesIO(edited(image, projection(codec, source, index, m.key))[0]) for m in index.members}
        out = BytesIO(); codec.rebuild(source, index, targets, out, dict(CONFIG))
        fresh = codec.inspect(BytesIO(out.getvalue()), dict(CONFIG))
        offsets = [m.state.layout.stream_offset for m in fresh.members]
        self.assertEqual(len(set(offsets)), 2)
        self.assertTrue(all(value >= len(resource) and value % 16 == 0 for value in offsets))
        for member in fresh.members:
            self.assertEqual(projection(codec, BytesIO(out.getvalue()), fresh, member.key), targets[member.key].getvalue())

    def test_many_shared_native_ranges_refuse_aggregate_before_any_projection(self):
        native=texture(width=512,height=512,pixels=bytes(512*512*4),streamed=True,
            resource='owned.resS',unity_version=ENGINE)
        # Seventeen descriptors all alias ONE1MiB sidecar range. Physical and
        # expanded input stay below2MiB, but projected aggregate exceeds16MiB.
        asset,*_=fixture([(n+1,28,native) for n in range(17)],version=22,unity_version=ENGINE)
        raw=bundle_fixture([('owned.assets',asset),('owned.resS',b'GAP'+bytes(512*512*4))],
            format_version=8,engine=ENGINE,chunk_size=65536,node_flags={0:4,1:0},extra_flags=0x200)
        self.assertLess(len(raw),2*1024**2)
        codec=Streamed2021BundleCodec()
        def forbidden_projection(*args,**kwargs):raise AssertionError('Projection before aggregate admission')
        codec.projected=forbidden_projection
        with self.assertRaises(GameAssetError) as failure:codec.inspect(BytesIO(raw),dict(CONFIG))
        self.assertEqual(failure.exception.code,'limit')

    def test_many_tiny_shared_ranges_refuse_independent_member_count(self):
        native=texture(width=1,height=1,pixels=bytes(4),streamed=True,
            resource='owned.resS',unity_version=ENGINE)
        asset,*_=fixture([(n+1,28,native) for n in range(4097)],version=22,unity_version=ENGINE)
        raw=bundle_fixture([('owned.assets',asset),('owned.resS',b'GAP'+bytes(4))],
            format_version=8,engine=ENGINE,chunk_size=65536,node_flags={0:4,1:0},extra_flags=0x200)
        self.assertLess(len(raw),2*1024**2)
        codec=Streamed2021BundleCodec()
        def forbidden_projection(*args,**kwargs):raise AssertionError('Projection before count admission')
        codec.projected=forbidden_projection
        with self.assertRaises(GameAssetError) as failure:codec.inspect(BytesIO(raw),dict(CONFIG))
        self.assertEqual(failure.exception.code,'limit')

    def test_uint64_descriptor_is_not_truncated_to_uint32(self):
        native = texture(streamed=True, offset=(1 << 32) + 19, unity_version=ENGINE)
        layout = describe(native, ENGINE, len(native))
        self.assertEqual(layout.stream_offset, (1 << 32) + 19)
        self.assertEqual(struct.unpack_from('<QI', native, layout.pixel_offset), ((1 << 32) + 19,16))

    def test_extra_native_tails_remain_opaque(self):
        for tail in (b'\0', b'OWNED'):
            with self.subTest(tail=tail):
                codec, _i, source, index, raw, *_ = self.setup_owned(native_tail=tail)
                self.assertEqual(index.members, ())
                out=BytesIO(); codec.rebuild(source,index,{},out,dict(CONFIG))
                self.assertEqual(out.getvalue(),raw)

    def test_wrong_engine_node_config_and_private_image_variant_are_rejected(self):
        codec = Streamed2021BundleCodec(); image = Streamed2021ImageCodec()
        for config in ({**CONFIG, 'unity_version':'2019.4.36f1'}, {**CONFIG, 'extra':True},
                       {**CONFIG, 'resource_file':'owned.assets'}, {**CONFIG, 'asset_file':'../escape'}):
            with self.subTest(config=config), self.assertRaises(GameAssetError): codec.validate_config(config)
        with self.assertRaises(GameAssetError):
            image.validate_config({'variant':'texture2d-raw-player-inline-v1','unity_version':ENGINE})

    def test_unknown_replacements_and_changed_envelope_prefix_refuse_before_output(self):
        codec, image, source, index, *_ = self.setup_owned()
        body = projection(codec,source,index,index.members[0].key)
        changed=bytearray(body);changed[0]^=1
        for targets in ({'missing':BytesIO(body)}, {index.members[0].key:BytesIO(bytes(changed))},
                        {index.members[0].key:BytesIO(body+b'extra')}):
            out=BytesIO()
            with self.assertRaises(GameAssetError): codec.rebuild(source,index,targets,out,dict(CONFIG))
            self.assertEqual(out.getvalue(),b'')

    def test_every_public_snapshot_field_and_default_presence_bound(self):
        codec, image, source, index, *_ = self.setup_owned()
        for changed in (replace(index, codec_id='vn_unity_container:foreign'),
                        replace(index,state=replace(index.state,source_sha256=bytes(32))),
                        replace(index,members=(replace(index.members[0],size=99),)+index.members[1:])):
            with self.subTest(changed=changed.codec_id), self.assertRaises(GameAssetError):
                codec.read_member(source,changed,index.members[0].key,BytesIO(),dict(CONFIG))
        document=image.decode(projection(codec,source,index,index.members[0].key),dict(IMAGE_CONFIG))
        object.__delattr__(document,'api_version')
        with self.assertRaises(GameAssetError): image.encode(document,{},dict(IMAGE_CONFIG))

    def test_mapping_callback_cannot_modify_authoritative_snapshot_or_configuration(self):
        codec, image, source, index, *_ = self.setup_owned()
        incoming_config=dict(CONFIG)
        class MappingCallback(Mapping):
            def __len__(self): return 0
            def __iter__(self): return iter(())
            def __getitem__(self,key): raise KeyError(key)
            def items(self):
                object.__setattr__(index.state,'source_size',1)
                return iter(())
        out=BytesIO()
        with self.assertRaises(GameAssetError): codec.rebuild(source,index,MappingCallback(),out,incoming_config)
        self.assertEqual(out.getvalue(),b'')

    def test_hostile_lookup_key_and_foreign_metaclass_never_receive_callbacks(self):
        codec,image,source,index,*_=self.setup_owned()
        callbacks=[];selected=index.members[0]
        class HostileKey:
            def __hash__(self):return hash(selected.key)
            def __eq__(self,other):callbacks.append('equality');return True
        hostile={HostileKey():selected,index.members[1].key:index.members[1]}
        object.__setattr__(index,'_members_by_key',MappingProxyType(hostile))
        out=BytesIO()
        with self.assertRaises(GameAssetError):codec.read_member(source,index,selected.key,out,dict(CONFIG))
        self.assertEqual(callbacks,[]);self.assertEqual(out.getvalue(),b'')
        class ForeignMeta(type):
            def __eq__(self,other):callbacks.append('metaclass_equality');return False
            def __hash__(self):callbacks.append('metaclass_hash');return 0
        class Foreign(metaclass=ForeignMeta):pass
        with self.assertRaises(GameAssetError):captured(Foreign())
        self.assertEqual(callbacks,[])

    def test_source_change_after_output_callback_is_reported_and_input_not_written(self):
        codec, image, source, index, raw, *_ = self.setup_owned()
        class MovingOutput(BytesIO):
            def write(self,value):
                source.seek(0); source.write(b'X')
                return super().write(value)
        with self.assertRaises(GameAssetError): codec.rebuild(source,index,{},MovingOutput(),dict(CONFIG))
        self.assertEqual(source.getvalue()[1:],raw[1:])

    def test_config_change_in_output_callback_is_reported(self):
        codec, image, source, index, *_ = self.setup_owned()
        config=dict(CONFIG)
        class ConfigOutput(BytesIO):
            def write(self,value):
                config['unity_version']='2019.4.36f1'
                return super().write(value)
        with self.assertRaises(GameAssetError): codec.rebuild(source,index,{},ConfigOutput(),config)

    def test_source_cursor_changes_during_output_are_harmless(self):
        codec, image, source, index, raw, *_ = self.setup_owned()
        class MovingOutput(BytesIO):
            def write(self,value):
                source.seek(2)
                return super().write(value)
        out=MovingOutput();codec.rebuild(source,index,{},out,dict(CONFIG))
        self.assertEqual(out.getvalue(),raw)

    def test_cancellation_checked_before_and_during_native_output(self):
        raw,*_=owned()
        class Cancel:
            def __init__(self):self.active=False
            def check(self):
                if self.active:raise GameAssetError('cancelled','Owned cancellation')
        token=Cancel();codec=Streamed2021BundleCodec(token);index=codec.inspect(BytesIO(raw),dict(CONFIG))
        token.active=True;out=BytesIO()
        with self.assertRaises(GameAssetError):codec.rebuild(BytesIO(raw),index,{},out,dict(CONFIG))
        self.assertEqual(out.getvalue(),b'')
        token.active=False
        class CancellingOutput(BytesIO):
            def write(self,value):
                result=super().write(value);token.active=True;return result
        with self.assertRaises(GameAssetError):codec.rebuild(BytesIO(raw),index,{},CancellingOutput(),dict(CONFIG))

    def test_separately_opened_real_file_alias_and_nonempty_output_refuse(self):
        raw,*_=owned();codec=Streamed2021BundleCodec()
        with tempfile.TemporaryDirectory(prefix='owned2021-fileio-') as folder:
            path=Path(folder)/'source';path.write_bytes(raw)
            with path.open('rb',buffering=0) as source,path.open('rb',buffering=0) as output:
                index=codec.inspect(source,dict(CONFIG))
                with self.assertRaises(GameAssetError):codec.rebuild(source,index,{},output,dict(CONFIG))
            self.assertEqual(path.read_bytes(),raw)
        source=BytesIO(raw);index=codec.inspect(source,dict(CONFIG));out=BytesIO(b'existing')
        with self.assertRaises(GameAssetError):codec.rebuild(source,index,{},out,dict(CONFIG))
        self.assertEqual(out.getvalue(),b'existing')

    def test_unsupported_nonzero_bundle_digest_allows_noop_but_refuses_edit(self):
        codec,image,source,index,raw,*_=self.setup_owned(opaque_digest=b'H'*16)
        out=BytesIO();codec.rebuild(source,index,{},out,dict(CONFIG));self.assertEqual(out.getvalue(),raw)
        target,_=edited(image,projection(codec,source,index,index.members[0].key));out=BytesIO()
        with self.assertRaises(GameAssetError):codec.rebuild(source,index,{index.members[0].key:BytesIO(target)},out,dict(CONFIG))
        self.assertEqual(out.getvalue(),b'')

    def test_real_fileio_workspace_fresh_and_shared_delta(self):
        from scriptneko.sdk import CodecRef, GameSource, GameAssetRule, GameProfile, NativePackageContext
        from scriptneko.game_assets.registry import GameAssetRegistry
        from scriptneko.formats.registry import FormatRegistry
        from scriptneko.game_assets.workspace import create_workspace,export_workspace
        from scriptneko.game_patches.delta import encode,decode
        raw,*_=owned(mip_count=3)
        codec,image=Streamed2021BundleCodec(),Streamed2021ImageCodec()
        registry=GameAssetRegistry();registry.register_archive_codec(codec);registry.register_image_codec(image)
        formats=FormatRegistry();context=NativePackageContext('en','pl')
        def profile(data):
            return GameProfile('vn_unity_container:owned2021','1.0.0','Owned fixture','Unity','Synthetic2021',
                (GameSource('owned.bundle',CodecRef(codec.codec_id,codec.version,dict(CONFIG)),
                    (GameAssetRule('*','image',CodecRef(image.codec_id,image.version,dict(IMAGE_CONFIG))),),sha256(data).hexdigest()),))
        with tempfile.TemporaryDirectory(prefix='owned2021-host-') as directory:
            root=Path(directory);source=root/'owned.bundle';source.write_bytes(raw)
            with source.open('rb',buffering=0) as stream:
                workspace=create_workspace({'owned.bundle':stream},profile(raw),root/'workspace',registry,formats,
                    context=context,import_kinds=['image'],reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']),2)
            self.assertEqual(sum(len(a['frames']) for a in workspace.manifest['assets']),6)
            noop=export_workspace(workspace.root,root/'noop',registry,formats,reserve_bytes=0)
            self.assertEqual((noop.root/'owned.bundle').read_bytes(),raw)
            asset=workspace.manifest['assets'][0];frame=asset['frames'][1]
            width,height,rgba=decode_png_rgba((workspace.root/frame['image_path']).read_bytes())
            wanted=bytes([rgba[0]^1])+rgba[1:];png=encode_rgba_png(width,height,wanted)
            edited_workspace=export_workspace(workspace.root,root/'edited',registry,formats,
                image_replacements={frame['image_path']:png},reserve_bytes=0)
            built=(edited_workspace.root/'owned.bundle').read_bytes();self.assertNotEqual(built,raw)
            with (edited_workspace.root/'owned.bundle').open('rb',buffering=0) as stream:
                fresh=create_workspace({'owned.bundle':stream},profile(built),root/'fresh',registry,formats,
                    context=context,import_kinds=['image'],reserve_bytes=0)
            bykey={a['member_key']:a for a in fresh.manifest['assets']}
            for old in workspace.manifest['assets']:
                new=bykey[old['member_key']]
                for old_frame,new_frame in zip(old['frames'],new['frames'],strict=True):
                    expected=png if old is asset and old_frame['frame_id']==frame['frame_id'] else (workspace.root/old_frame['image_path']).read_bytes()
                    self.assertEqual((fresh.root/new_frame['image_path']).read_bytes(),expected)
            delta=root/'delta';applied=root/'applied'
            with source.open('rb',buffering=0) as original,(edited_workspace.root/'owned.bundle').open('rb',buffering=0) as target,delta.open('xb',buffering=0) as output:
                result=encode(original,target,output,original_size=len(raw),output_size=len(built))
            with source.open('rb',buffering=0) as original,delta.open('rb',buffering=0) as patch,applied.open('xb',buffering=0) as output:
                decode(original,patch,output,original_size=len(raw),output_size=len(built))
            self.assertEqual(applied.read_bytes(),built)
            self.assertEqual(result['original_sha256'],sha256(raw).hexdigest())
            self.assertEqual(source.read_bytes(),raw)



if __name__=='__main__':unittest.main()
