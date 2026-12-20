"""Synthetic ICO qualification; no proprietary inputs or game execution."""
from io import BytesIO
from pathlib import Path
import struct,unittest
import random
from dataclasses import replace
from hashlib import sha256
from tempfile import TemporaryDirectory
from PIL import Image
from scriptneko.sdk import (GameAssetError,encode_rgba_png,decode_png_rgba,CodecRef,GameAssetRule,
                            GameProfile,GameSource,NativePackageContext)
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from tests.test_gierki_renpy_graphics_profiles import archive,providers,RPA_CONFIG
from tests.test_rewrite_rpyc import fixture as dialogue_fixture,say,text,RPC2_VARIANT

from plugins.vn_renpy_container import ico_dib32 as module
cfg={'variant':'ico-dib32-alpha-zero-mask-v1'}

def fixture(sizes=((2,2),(3,2))):
    directory=[];bodies=[];offset=6+16*len(sizes)
    for frame,(w,h) in enumerate(sizes):
        pixels=bytes((30+frame,60,90,128))*(w*h)
        xor=b''.join(bytes((90,60,30+frame,128)) for _ in range(w*h))
        mask=b'\0'*(((w+31)//32)*4*h)
        dib=struct.pack('<IiiHHIIiiII',40,w,2*h,1,32,0,len(xor)+len(mask),0,0,0,0)+xor+mask
        directory.append(struct.pack('<BBBBHHII',w%256,h%256,0,0,0,32,len(dib),offset))
        bodies.append(dib);offset+=len(dib)
    return struct.pack('<HHH',0,1,len(sizes))+b''.join(directory)+b''.join(bodies)+b'owned-trailer'

class IcoCandidateTests(unittest.TestCase):
    def setUp(self):self.codec=module.IcoDib32Codec();self.raw=fixture()
    def test_exact_noop_and_pillow_decode_agree_for_every_frame(self):
        doc=self.codec.decode(self.raw,cfg)
        self.assertEqual(self.codec.encode(doc,{},cfg),self.raw)
        with Image.open(BytesIO(self.raw)) as independent:
            self.assertEqual(set(independent.ico.sizes()),{(2,2),(3,2)})
            for frame in doc.frames:
                self.assertEqual(independent.ico.getimage((frame.width,frame.height)).convert('RGBA').tobytes(),decode_png_rgba(frame.png)[2])
                self.assertEqual(self.codec.encode(doc,{frame.frame_id:frame.png},cfg),self.raw)
    def test_changed_one_frame_preserves_other_frame_directory_and_all_masks(self):
        doc=self.codec.decode(self.raw,cfg);entries=module.parse(self.raw)
        old=decode_png_rgba(doc.frames[0].png)[2];changed=bytes((200,4,6,255))+old[4:]
        output=self.codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,2,changed)},cfg)
        self.assertEqual(output[:6+16*2],self.raw[:6+16*2]);self.assertTrue(output.endswith(b'owned-trailer'))
        self.assertEqual(output[entries[1][2]:entries[1][2]+entries[1][3]],self.raw[entries[1][2]:entries[1][2]+entries[1][3]])
        for w,h,offset,size,xor,_ in entries:
            mask=xor+4*w*h
            self.assertEqual(output[mask:offset+size],self.raw[mask:offset+size])
        with Image.open(BytesIO(output)) as independent:
            self.assertEqual(independent.ico.getimage((2,2)).convert('RGBA').tobytes(),changed)
    def test_zero_alpha_pixel_with_other_nonzero_alpha_matches_pillow(self):
        doc=self.codec.decode(self.raw,cfg);old=decode_png_rgba(doc.frames[0].png)[2]
        changed=bytes((9,8,7,0))+old[4:]
        output=self.codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,2,changed)},cfg)
        with Image.open(BytesIO(output)) as independent:
            self.assertEqual(independent.ico.getimage((2,2)).convert('RGBA').tobytes(),changed)
    def test_nonzero_mask_padding_is_preserved(self):
        raw=bytearray(self.raw);entry=module.parse(self.raw)[0];mask=entry[4]+entry[0]*entry[1]*4
        raw[mask+1]=255
        doc=self.codec.decode(bytes(raw),cfg)
        self.assertEqual(self.codec.encode(doc,{},cfg),bytes(raw))
    def test_fail_closed_on_invalid_structure_and_metadata(self):
        variants=[self.raw[:-20],fixture(((2,2),(2,2)))]
        overlap=bytearray(self.raw);offset=struct.unpack_from('<I',overlap,6+12)[0];struct.pack_into('<I',overlap,22+12,offset);variants.append(bytes(overlap))
        mask=bytearray(self.raw);entry=module.parse(self.raw)[0];mask[entry[4]+entry[0]*entry[1]*4]=128;variants.append(bytes(mask))
        invalid_depth=bytearray(self.raw);struct.pack_into('<H',invalid_depth,6+6,24);variants.append(bytes(invalid_depth))
        invalid_compression=bytearray(self.raw);struct.pack_into('<I',invalid_compression,entry[2]+16,1);variants.append(bytes(invalid_compression))
        transparent=bytearray(self.raw)
        for i in range(entry[0]*entry[1]):transparent[entry[4]+i*4+3]=0
        variants.append(bytes(transparent))
        for raw in variants:
            with self.subTest(length=len(raw)),self.assertRaises(GameAssetError):self.codec.decode(raw,cfg)
    def test_reject_unknown_frames_changed_dimensions_and_forged_snapshot(self):
        doc=self.codec.decode(self.raw,cfg)
        with self.assertRaises(GameAssetError):self.codec.encode(doc,{'not-a-frame':doc.frames[0].png},cfg)
        with self.assertRaises(GameAssetError):self.codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(1,1,b'\xff'*4)},cfg)
        fake=replace(doc,frames=(replace(doc.frames[0],png=encode_rgba_png(2,2,b'\xff'*16)),*doc.frames[1:]))
        with self.assertRaises(GameAssetError):self.codec.encode(fake,{},cfg)
        with self.assertRaises(GameAssetError):self.codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,2,b'\0'*16)},cfg)
    def test_replacement_mapping_capture_rejects_inconsistent_lengths(self):
        from collections.abc import Mapping
        class Changing(Mapping):
            def __len__(self):return 1
            def __iter__(self):return iter(())
            def __getitem__(self,key):raise KeyError(key)
        with self.assertRaises(GameAssetError):self.codec.encode(self.codec.decode(self.raw,cfg),Changing(),cfg)
    def test_mutated_inputs_fail_closed_or_remain_byte_exact_on_noop(self):
        rng=random.Random(72931)
        for _ in range(300):
            raw=bytearray(self.raw)
            for _ in range(rng.randrange(1,5)):
                position=rng.randrange(len(raw));raw[position]^=1<<rng.randrange(8)
            raw=bytes(raw)
            try:document=self.codec.decode(raw,cfg)
            except GameAssetError:continue
            self.assertEqual(self.codec.encode(document,{},cfg),raw)
    def test_owned_workspace_noop_and_joint_dialogue_icon_edit(self):
        script=dialogue_fixture([say(text('Owned source text'))],variant=RPC2_VARIANT)
        raw=archive([('scene.rpyc',script),('gui/icon.ico',self.raw),('opaque.bin',b'owned-opaque')])
        source=GameSource('game/archive.rpa',CodecRef('vn_renpy_container:rpa3-py2','1.0.0',RPA_CONFIG),(
            GameAssetRule('scene.rpyc','dialogue',CodecRef('vn_renpy_container:rpyc','1.0.0',{'variant':RPC2_VARIANT})),
            GameAssetRule('gui/icon.ico','image',CodecRef('vn_renpy_container:ico-dib32','1.0.0',cfg)),),sha256(raw).hexdigest())
        profile=GameProfile('fixture:ico','1.0.0','Owned ICO','Synthetic','Test',(source,))
        assets,formats=providers()
        with TemporaryDirectory(prefix='sn-ico-owned-') as temporary:
            root=Path(temporary)
            workspace=create_workspace({source.name:BytesIO(raw)},profile,root/'work',assets,formats,
              context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
            icon=next(a for a in workspace.manifest['assets'] if a['kind']=='image')
            dialogue=next(a for a in workspace.manifest['assets'] if a['kind']=='dialogue')
            self.assertEqual(len(icon['frames']),2)
            nochange=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((nochange.root/source.name).read_bytes(),raw)
            adapter=formats.get('vn_renpy_container:rpyc');config={'variant':RPC2_VARIANT}
            parsed=adapter.parse((workspace.root/dialogue['document_path']).read_bytes(),config)
            revised=adapter.render(parsed,{parsed.units[0].key:'Owned changed text'},config)
            frame=icon['frames'][0];original=(workspace.root/frame['image_path']).read_bytes()
            w,h,pixels=decode_png_rgba(original);pixels=bytes((190,8,7,255))+pixels[4:]
            result=export_workspace(workspace.root,root/'out',assets,formats,
                document_replacements={dialogue['document_path']:revised},
                image_replacements={frame['image_path']:encode_rgba_png(w,h,pixels)},reserve_bytes=0)
            native=assets.get_archive_codec(source.archive.codec_id,source.archive.version)
            with (result.root/source.name).open('rb') as stream:
                index=native.inspect(stream,RPA_CONFIG)
                found={}
                for member in index.members:
                    sink=BytesIO();native.read_member(stream,index,member.key,sink,RPA_CONFIG);found[member.name]=sink.getvalue()
            self.assertEqual(found['scene.rpyc'],revised);self.assertEqual(found['opaque.bin'],b'owned-opaque')
            before=self.codec.decode(self.raw,cfg);after=self.codec.decode(found['gui/icon.ico'],cfg)
            self.assertEqual(decode_png_rgba(after.frames[0].png)[2],pixels)
            self.assertEqual(after.frames[1].png,before.frames[1].png)

if __name__=='__main__':unittest.main()
