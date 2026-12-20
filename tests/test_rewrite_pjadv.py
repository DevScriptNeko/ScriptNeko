# SPDX-License-Identifier: GPL-3.0-only
"""Owned PAC2/EPA fixtures; no game files, executables or external decoders."""
from dataclasses import replace
from io import BytesIO
from types import MappingProxyType
from unittest.mock import patch
from hashlib import sha256
from pathlib import Path
import tempfile
import struct
import unittest

from plugins.vn_pjadv.archive import PAC2ArchiveCodec,CONFIG as PAC_CONFIG,COLLISION_CONFIG
from plugins.vn_pjadv.epa import EPAImageCodec,CONFIG as EPA_CONFIG
from scriptneko.sdk import Cancellation,GameAssetError,PluginError,decode_png_rgba,encode_rgba_png,PluginContext,NativePackageContext,profile_from_dict


def pac_fixture(files=None):
    files=files or [('own-a.bin',b'Owned A'),('own-b.bin',b'Owned B')]
    names=b''.join(name.encode('cp932').ljust(32,b'\0') for name,_ in files)
    fields=bytearray();payload=bytearray()
    for _,data in files:
        fields.extend(struct.pack('<II',len(payload),len(data)));payload.extend(data)
    return b'GAMEDAT PAC2'+struct.pack('<I',len(files))+names+fields+payload+b'Owned native trailer'


def epa_fixture(width=2,height=1,color=2,planar=None,stream=None):
    channels=3 if color==1 else 4
    planar=planar if planar is not None else bytes(index%256 for index in range(width*height*channels))
    if stream is None:
        stream=b''.join(bytes([len(planar[start:start+7])])+planar[start:start+7] for start in range(0,len(planar),7))
    return b'EP\x01\x01'+bytes([color])+bytes(3)+struct.pack('<II',width,height)+stream


class PAC2Tests(unittest.TestCase):
    def setUp(self):self.codec=PAC2ArchiveCodec()

    def test_native_names_order_noop_and_append_preserve_unselected(self):
        raw=pac_fixture([('画像.epa',b'Owned image'),('opaque.bin',b'Owned opaque')])
        source=BytesIO(raw);index=self.codec.inspect(source,PAC_CONFIG)
        self.assertEqual([m.name for m in index.members],['画像.epa','opaque.bin'])
        for replacement in ({},{index.members[0].key:BytesIO(b'Owned image')}):
            out=BytesIO();self.codec.rebuild(source,index,replacement,out,PAC_CONFIG)
            self.assertEqual(out.getvalue(),raw)
        for target in (b'Owned longer native resource',b'X',b''):
            out=BytesIO();self.codec.rebuild(source,index,{index.members[0].key:BytesIO(target)},out,PAC_CONFIG)
            output=out.getvalue();base=len(index.state.metadata)
            self.assertEqual(output[base:len(raw)],raw[base:])
            self.assertEqual(output[16:16+64],raw[16:16+64])
            newsource=BytesIO(output);newindex=self.codec.inspect(newsource,PAC_CONFIG)
            for member,expected in zip(newindex.members,(target,b'Owned opaque')):
                sink=BytesIO();self.codec.read_member(newsource,newindex,member.key,sink,PAC_CONFIG)
                self.assertEqual(sink.getvalue(),expected)
        self.assertEqual(source.getvalue(),raw)

    def test_directory_and_forged_snapshot_refusals_before_payload(self):
        raw=pac_fixture();index=self.codec.inspect(BytesIO(raw),PAC_CONFIG)
        for state in (replace(index.state,size=float(index.state.size)),
                      replace(index.state,entries=tuple((n,float(o),s) for n,o,s in index.state.entries))):
            forged=replace(index,state=state)
            with self.assertRaises(GameAssetError):self.codec.read_member(BytesIO(raw),forged,index.members[0].key,BytesIO(),PAC_CONFIG)
        member=replace(index.members[0]);object.__setattr__(member.state,'offset',0)
        forged=replace(index,members=(member,index.members[1]))
        with self.assertRaises(GameAssetError):self.codec.read_member(BytesIO(raw),forged,member.key,BytesIO(),PAC_CONFIG)
        fresh=self.codec.inspect(BytesIO(raw),PAC_CONFIG)
        self.assertNotEqual(fresh.members[0].state.offset,0)
        object.__setattr__(fresh,'_members_by_key',MappingProxyType({m.key:fresh.members[-1] for m in fresh.members}))
        with self.assertRaises(GameAssetError):self.codec.rebuild(BytesIO(raw),fresh,{},BytesIO(),PAC_CONFIG)

    def test_malformed_paths_collisions_counts_offsets_overlap_and_sizes(self):
        raw=pac_fixture()
        cases=[b'',raw[:15],b'GAMEDAT PACK'+raw[12:],raw[:12]+struct.pack('<I',0)+raw[16:],
               pac_fixture([('../unsafe',b'Own')]),pac_fixture([('dup.bin',b'Own'),('DUP.bin',b'Other')]),
               raw[:80]+struct.pack('<II',0xffffffff,7)+raw[88:],
               raw[:88]+struct.pack('<II',1,7)+raw[96:]]
        for data in cases:
            with self.subTest(data=data[:16]),self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(data),PAC_CONFIG)
        with self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(raw),{})

    def test_changed_header_stops_before_dependent_directory_read(self):
        raw=pac_fixture();index=self.codec.inspect(BytesIO(raw),PAC_CONFIG);reads=[]
        class Source(BytesIO):
            def read(self,count=-1):reads.append((self.tell(),count));return super().read(count)
        changed=raw[:12]+struct.pack('<I',1)+raw[16:]
        with self.assertRaises(GameAssetError):self.codec.read_member(Source(changed),index,index.members[0].key,BytesIO(),PAC_CONFIG)
        self.assertEqual(reads,[(0,16)])

    def test_callback_cannot_redirect_captured_private_extent(self):
        raw=pac_fixture();index=self.codec.inspect(BytesIO(raw),PAC_CONFIG);member=index.members[0]
        original=member.state.offset;other=index.members[1].state.offset
        class Output(BytesIO):
            def write(self,value):
                object.__setattr__(member.state,'offset',original if value else other)
                return super().write(value)
        out=Output();self.codec.read_member(BytesIO(raw),index,member.key,out,PAC_CONFIG)
        self.assertEqual(out.getvalue(),b'Owned A')

    def test_cache_is_bounded_private_and_cancellation_remains_active(self):
        for letter in 'abc':self.codec.inspect(BytesIO(pac_fixture([(letter+'.bin',b'Owned')])),PAC_CONFIG)
        self.assertEqual(len(self.codec._cache),2)
        self.assertLessEqual(self.codec._cache_bytes,32*1024**2)
        with self.assertRaises(PluginError):PAC2ArchiveCodec(Cancellation(lambda:True)).inspect(BytesIO(pac_fixture()),PAC_CONFIG)

    def test_explicit_ordinal_collision_projection_preserves_native_names_and_records(self):
        raw=pac_fixture([('dup.EPA',b'Owned first'),('DUP.epa',b'Owned second'),('unique.bin',b'Owned opaque')])
        source=BytesIO(raw);index=self.codec.inspect(source,COLLISION_CONFIG)
        self.assertEqual([m.name for m in index.members],['__pac2_member_000000/dup.EPA','__pac2_member_000001/DUP.epa','unique.bin'])
        with self.assertRaises(GameAssetError):self.codec.inspect(source,PAC_CONFIG)
        empty=BytesIO();self.codec.rebuild(source,index,{},empty,COLLISION_CONFIG)
        self.assertEqual(empty.getvalue(),raw)
        changed=BytesIO();self.codec.rebuild(source,index,{index.members[1].key:BytesIO(b'Owned changed second')},changed,COLLISION_CONFIG)
        self.assertEqual(changed.getvalue()[16:16+32*3],raw[16:16+32*3])
        self.assertEqual(changed.getvalue()[len(index.state.metadata):len(raw)],raw[len(index.state.metadata):])
        updated=self.codec.inspect(changed,COLLISION_CONFIG)
        for member,expected in zip(updated.members,(b'Owned first',b'Owned changed second',b'Owned opaque')):
            output=BytesIO();self.codec.read_member(changed,updated,member.key,output,COLLISION_CONFIG)
            self.assertEqual(output.getvalue(),expected)
        forged=replace(index,members=(replace(index.members[0],name='__pac2_member_999999/dup.EPA'),)+index.members[1:])
        with self.assertRaises(GameAssetError):self.codec.read_member(source,forged,index.members[0].key,BytesIO(),COLLISION_CONFIG)
        plain=pac_fixture()
        self.assertEqual(self.codec.inspect(BytesIO(plain),PAC_CONFIG).members,self.codec.inspect(BytesIO(plain),COLLISION_CONFIG).members)
        prefixed=pac_fixture([('dup.EPA',b'First'),('dup.EPA',b'Second'),('__pac2_member_000000',b'Flat native name')])
        projected=self.codec.inspect(BytesIO(prefixed),COLLISION_CONFIG)
        self.assertEqual(len({m.name.casefold() for m in projected.members}),3)
        self.assertEqual(projected.members[2].name,'__pac2_member_000000')


class EPATests(unittest.TestCase):
    def setUp(self):self.codec=EPAImageCodec()

    def test_literal_layout_and_all_noops(self):
        for color,planar,expected in ((1,b'\x01\x02\x03',b'\x03\x02\x01\xff'),
                                      (2,b'\x01\x02\x03\x04',b'\x03\x02\x01\x04')):
            raw=epa_fixture(1,1,color,planar)
            image=self.codec.decode(raw,EPA_CONFIG)
            self.assertEqual(decode_png_rgba(image.frames[0].png),(1,1,expected))
            self.assertEqual(self.codec.encode(image,{},EPA_CONFIG),raw)
            self.assertEqual(self.codec.encode(image,{'image':image.frames[0].png},EPA_CONFIG),raw)

    def test_overlapping_backreference_and_extended_count(self):
        # One owned zero literal followed by distance1, count11 =>4BGR pixels.
        raw=epa_fixture(4,1,1,stream=b'\x01\x00\x18\x0b')
        image=self.codec.decode(raw,EPA_CONFIG)
        self.assertEqual(decode_png_rgba(image.frames[0].png)[2],b'\0\0\0\xff'*4)

    def test_one_pixel_literal_writer_retains_header_and_exact_native_pixels(self):
        for color in (1,2):
            raw=epa_fixture(color=color);image=self.codec.decode(raw,EPA_CONFIG)
            width,height,pixels=decode_png_rgba(image.frames[0].png)
            changed=bytes([pixels[0]^1])+pixels[1:]
            png=encode_rgba_png(width,height,changed)
            native=self.codec.encode(image,{'image':png},EPA_CONFIG)
            self.assertEqual(native[:16],raw[:16])
            self.assertEqual(decode_png_rgba(self.codec.decode(native,EPA_CONFIG).frames[0].png)[2],changed)

    def test_malformed_dimensions_runs_distances_and_trailing_are_rejected(self):
        raw=epa_fixture()
        cases=[b'',raw[:15],raw+b'X',epa_fixture(stream=b'\0'),epa_fixture(stream=b'\x11'),
               epa_fixture(stream=b'\x18'),epa_fixture(stream=b'\x0f'+bytes(15)),
               epa_fixture(0,1),epa_fixture(8193,1,stream=b'\x01\0'),
               raw[:3]+b'\x02'+raw[4:],raw[:4]+b'\x00'+raw[5:],raw[:5]+b'\x01'+raw[6:]]
        for data in cases:
            with self.subTest(data=data[:16]),self.assertRaises(GameAssetError):self.codec.decode(data,EPA_CONFIG)
        with self.assertRaises(GameAssetError):self.codec.decode(raw,{})

    def test_forged_snapshot_views_unknown_frames_geometry_and_alpha(self):
        raw=epa_fixture(color=1);image=self.codec.decode(raw,EPA_CONFIG)
        for forged in (replace(image,state=None),replace(image,state=replace(image.state,width=2.0)),
                       replace(image,frames=(replace(image.frames[0],state={'forged':True}),))):
            with self.assertRaises(GameAssetError):self.codec.encode(forged,{},EPA_CONFIG)
        with self.assertRaises(GameAssetError):self.codec.encode(image,{'other':image.frames[0].png},EPA_CONFIG)
        with self.assertRaises(GameAssetError):self.codec.encode(image,{'image':encode_rgba_png(1,1,bytes(4))},EPA_CONFIG)
        with self.assertRaises(GameAssetError):self.codec.encode(image,{'image':encode_rgba_png(2,1,bytes(8))},EPA_CONFIG)
        with self.assertRaises(PluginError):EPAImageCodec(Cancellation(lambda:True)).decode(raw,EPA_CONFIG)

    def test_pixel_cache_is_literal_bounded_and_cannot_retain_forged_snapshots(self):
        raw=epa_fixture();image=self.codec.decode(raw,EPA_CONFIG)
        object.__setattr__(image.state,'rgba',bytes(len(image.state.rgba)))
        with self.assertRaises(GameAssetError):self.codec.encode(image,{},EPA_CONFIG)
        fresh=self.codec.decode(raw,EPA_CONFIG)
        self.assertNotEqual(fresh.state.rgba,image.state.rgba)
        self.assertIsNot(fresh.state,image.state)
        for mutation in (raw+b'X',raw[:8]+struct.pack('<I',0)+raw[12:],
                         raw[:8]+struct.pack('<I',8193)+raw[12:],raw[:5]+b'\x01'+raw[6:]):
            with self.subTest(mutation=mutation[:16]),self.assertRaises(GameAssetError):
                self.codec.decode(mutation,EPA_CONFIG)
        self.assertEqual(self.codec.decode(raw,EPA_CONFIG).state.rgba,fresh.state.rgba)
        changed=epa_fixture(planar=b'abcdefgh')
        other=self.codec.decode(changed,EPA_CONFIG)
        self.assertNotEqual(other.state.rgba,fresh.state.rgba)
        self.codec.decode(epa_fixture(planar=b'ijklmnop'),EPA_CONFIG)
        self.assertEqual(len(self.codec._cache),2)
        self.assertLessEqual(self.codec._cache_bytes,64*1024**2)
        from plugins.vn_pjadv import epa
        with patch.object(epa,'MAX_CACHE_BYTES',1):
            uncached=EPAImageCodec();uncached.decode(raw,EPA_CONFIG)
            self.assertFalse(uncached._cache)
        self.codec.cancellation=Cancellation(lambda:True)
        with self.assertRaises(PluginError):self.codec.decode(changed,EPA_CONFIG)

    def test_owned_host_graphics_import_noop_edit_native_export(self):
        from plugins.vn_pjadv.plugin import setup
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.game_assets.workspace import create_workspace,export_workspace
        from scriptneko.formats import FormatRegistry
        context=PluginContext('vn_pjadv');setup(context)
        assets,formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():assets.register_image_codec(codec)
        native=epa_fixture();raw=pac_fixture([('owned.EPA',native),('opaque.bin',b'Owned opaque')])
        profile=profile_from_dict({'profile_id':'profile_taisho_alice1_graphics:owned','version':'1.0.0','name':'Owned graphics fixture','engine':'Owned PJADV','edition':'Synthetic',
            'sources':[{'name':'owned.dat','sha256':sha256(raw).hexdigest(),
                'archive':{'codec_id':'vn_pjadv:pac2','version':'1.0.0','config':PAC_CONFIG},
                'rules':[{'pattern':'owned.EPA','kind':'image','codec':{'codec_id':'vn_pjadv:epa','version':'1.0.0','config':EPA_CONFIG}},
                         {'pattern':'*','kind':'passthrough','codec':None}]}]})
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            workspace=create_workspace({'owned.dat':BytesIO(raw)},profile,root/'workspace',assets,formats,
                                       context=NativePackageContext('en','pl'),reserve_bytes=0)
            self.assertEqual([item['kind'] for item in workspace.manifest['assets']],['image'])
            noop=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((noop.root/'owned.dat').read_bytes(),raw)
            image=workspace.manifest['assets'][0]
            display=self.codec.decode(native,EPA_CONFIG)
            width,height,pixels=decode_png_rgba(display.frames[0].png)
            changed=bytes([pixels[0]^1])+pixels[1:]
            output=export_workspace(workspace.root,root/'edited',assets,formats,
                                    image_replacements={image['frames'][0]['image_path']:encode_rgba_png(width,height,changed)},reserve_bytes=0)
            stream=BytesIO((output.root/'owned.dat').read_bytes());codec=context.archive_codecs['vn_pjadv:pac2']
            index=codec.inspect(stream,PAC_CONFIG)
            for member in index.members:
                data=BytesIO();codec.read_member(stream,index,member.key,data,PAC_CONFIG)
                if member.name=='opaque.bin':self.assertEqual(data.getvalue(),b'Owned opaque')
                else:self.assertEqual(decode_png_rgba(self.codec.decode(data.getvalue(),EPA_CONFIG).frames[0].png)[2],changed)


if __name__=='__main__':unittest.main()
