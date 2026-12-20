"""Generated-only Birth profile checks; no game resources or network.

SPDX-License-Identifier: GPL-3.0-only
"""
from binascii import crc32
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO,UnsupportedOperation
import json
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_gamemaker_txtr.prefix_archive import FixedPrefixArchive,VARIANT
from plugins.vn_gamemaker_txtr.prefix_image import FixedPrefixPNG,VARIANT as IMAGE
from plugins.vn_gamemaker_txtr.prefix_wire import fit_prefix,merge_idat,png_info
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources,profile_capabilities
from scriptneko.game_patches.delta import encode,decode
from scriptneko.sdk import GameAssetError,NativePackageContext,decode_png_rgba,encode_rgba_png

ROOT=Path(__file__).resolve().parents[1]
PACKAGE='profile_birth_me_code_graphics'

def chunk(kind,raw):return struct.pack('>I',len(raw))+kind+raw+struct.pack('>I',crc32(kind+raw)&0xffffffff)
def noise(width=32,height=16):
    pixels=bytes(sha256(struct.pack('<I',index)).digest()[index%32] for index in range(width*height*4))
    return encode_rgba_png(width,height,pixels)
def uniform(width=32,height=16):return encode_rgba_png(width,height,bytes((17,61,122,0))*(width*height))

def fixture():
    general=bytearray(256);general[1]=17;struct.pack_into('<4I',general,44,2,0,0,0)
    general[72:112]=b'OWNED-OPAQUE-LICENSING-VALUES'.ljust(40,b'!')
    def section(tag,body):return tag+struct.pack('<I',len(body))+body
    before=section(b'GEN8',bytes(general))+section(b'CODE',b'OWNED CODE'*13)+section(b'STRG',b'OWNED REFS'*7)
    before+=section(b'TPAG',bytes(range(44)))+section(b'XTRA',b'OPAQUE DATA')
    body=8+len(before)+8;table_end=body+16;descriptor_end=table_end+36
    metadata=chunk(b'pHYs',struct.pack('>IIB',144,377,1))+chunk(b'gAMA',struct.pack('>I',45455))+chunk(b'sRGB',b'\0')
    images=[];starts=[];end=(descriptor_end+127)&~127
    for width,height in ((32,16),(20,20),(48,24)):
        png=noise(width,height);png=png[:33]+metadata+png[33:]
        starts.append(end);images.append(png);end=(end+len(png)+127)&~127
    txtr=bytearray(b'\xa5'*(end-body));struct.pack_into('<I',txtr,0,3)
    for ordinal,(start,png) in enumerate(zip(starts,images)):
        pointer=table_end+ordinal*12;struct.pack_into('<I',txtr,4+ordinal*4,pointer)
        struct.pack_into('<3I',txtr,pointer-body,0,1,start);txtr[start-body:start-body+len(png)]=png
    suffix=section(b'AUDO',b'OWNED AUDIO'*11)+section(b'TAIL',b'OPAQUE END')
    raw=b'FORM'+struct.pack('<I',end+len(suffix)-8)+before+section(b'TXTR',bytes(txtr))+suffix
    return raw,tuple((start,len(png),png) for start,png in zip(starts,images))

def loaded():
    manager=PluginManager(ROOT/'plugins')
    assert not [error for error in manager.discovery_errors if error['directory'] in ('vn_gamemaker_txtr',PACKAGE)]
    context=manager.load('vn_gamemaker_txtr')
    assets=GameAssetRegistry()
    for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
    for codec in context.image_codecs.values():assets.register_image_codec(codec)
    folder=plugin_path(ROOT / 'plugins', PACKAGE)
    manifest=json.loads((folder/'plugin.json').read_text(encoding='utf-8'))
    return manager,assets,manifest,read_profile_bundle(folder,manifest)[0]

class BirthGraphics(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))
        self.raw,self.slots=fixture();self.codec=FixedPrefixArchive();self.cfg={'variant':VARIANT}
        self.imagecfg={'variant':IMAGE};self.index=self.codec.inspect(BytesIO(self.raw),self.cfg)

    def test_profile_discovery_disabled_and_exact_source(self):
        manager,assets,manifest,profile=loaded();self.addCleanup(manager.shutdown)
        validate_manifest(manifest)
        self.assertFalse(manager.enabled('vn_gamemaker_txtr'));self.assertFalse(manager.enabled(PACKAGE))
        source,=profile.sources
        self.assertEqual(source.sha256,'75c93fb237e0c857925b76c830848ce4239079b81095e9d6c1d7b0aac7f74af2')
        self.assertEqual([r.pattern for r in source.rules],['textures/*.png'])
        self.assertEqual(profile_capabilities(profile,assets,FormatRegistry()),{'read':True,'write':True,'reason':None})
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({'data.win':BytesIO(b'unrelated')},profile,assets,context=NativePackageContext('ja','en'))
        self.assertEqual(error.exception.code,'source_fingerprint')

    def test_profile_selects_all_owned_fixture_atlases_and_preserves_noop(self):
        manager,assets,_,profile=loaded();self.addCleanup(manager.shutdown)
        source=replace(profile.sources[0],sha256=sha256(self.raw).hexdigest())
        profile=replace(profile,profile_id='owned:birth-all',sources=(source,))
        with tempfile.TemporaryDirectory(prefix='sn-birth-all-owned-') as directory:
            root=Path(directory)
            work=create_workspace({'data.win':BytesIO(self.raw)},profile,root/'work',assets,FormatRegistry(),
                                  context=NativePackageContext('ja','en'),reserve_bytes=0)
            self.assertEqual({item['member_name'] for item in work.manifest['assets']},
                             {'textures/00000.png','textures/00001.png','textures/00002.png'})
            same=export_workspace(work.root,root/'same',assets,FormatRegistry(),reserve_bytes=0)
            self.assertEqual((same.root/'data.win').read_bytes(),self.raw)

    def test_recompresses_only_when_fast_png_cannot_fit_original_prefix(self):
        width=height=256
        pixels=b''.join(bytes((((x//8)*7)%256,((y//8)*13)%256,((x+y)//16)%256,255))
                        for y in range(height) for x in range(width))
        original=BytesIO()
        with Image.frombytes('RGBA',(width,height),pixels) as canvas:
            canvas.save(original,format='PNG',compress_level=6)
        raw=original.getvalue()
        # Synthetic source includes innocuous physical-density metadata.
        metadata=chunk(b'pHYs',struct.pack('>IIB',144,377,1))
        raw=raw[:33]+metadata+raw[33:]
        changed=bytearray(pixels);changed[0]^=1
        target=encode_rgba_png(width,height,bytes(changed))
        self.assertGreater(len(target),len(raw))
        codec=FixedPrefixPNG();doc=codec.decode(raw,self.imagecfg)
        result=codec.encode(doc,{doc.frames[0].frame_id:target},self.imagecfg)
        self.assertEqual(len(result),len(raw))
        self.assertIn(metadata,result)
        restored=codec.decode(result,self.imagecfg)
        self.assertEqual(decode_png_rgba(restored.frames[0].png)[2],bytes(changed))

    def test_high_entropy_edit_still_refused_if_it_cannot_fit(self):
        raw=uniform(256,256)
        codec=FixedPrefixPNG();doc=codec.decode(raw,self.imagecfg)
        with self.assertRaises(GameAssetError) as error:
            codec.encode(doc,{doc.frames[0].frame_id:noise(256,256)},self.imagecfg)
        self.assertEqual(error.exception.code,'nonrepresentable')
        self.assertEqual(codec.encode(doc,{},self.imagecfg),raw)

    def test_zero_filter_retry_for_native_data_that_pillow_cannot_fit(self):
        width=height=192;generator=random.Random(100)
        palette=[bytes((generator.randrange(256),generator.randrange(256),generator.randrange(256),
                        generator.choice((0,255)))) for _ in range(32)]
        pixels=b''.join(palette[(x//5 ^ y//7)%32] for y in range(height) for x in range(width))
        stride=width*4
        scanlines=b''.join(b'\0'+pixels[y*stride:(y+1)*stride] for y in range(height))
        raw=(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+
             chunk(b'IDAT',zlib.compress(scanlines,6))+chunk(b'IEND',b''))
        changed=bytearray(pixels);changed[0]^=1
        pillow=BytesIO()
        with Image.frombytes('RGBA',(width,height),bytes(changed)) as canvas:
            canvas.save(pillow,format='PNG',compress_level=9)
        self.assertGreater(len(pillow.getvalue()),len(raw))
        codec=FixedPrefixPNG();doc=codec.decode(raw,self.imagecfg)
        result=codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(width,height,bytes(changed))},self.imagecfg)
        self.assertEqual(len(result),len(raw))
        restored=codec.decode(result,self.imagecfg)
        self.assertEqual(decode_png_rgba(restored.frames[0].png)[2],bytes(changed))

    def test_synthetic_host_noop_edit_reimport_and_delta(self):
        manager,assets,_,product=loaded();self.addCleanup(manager.shutdown);formats=FormatRegistry()
        source=product.sources[0]
        source=replace(source,sha256=sha256(self.raw).hexdigest(),rules=(replace(source.rules[0],pattern='textures/00000.png'),))
        profile=replace(product,profile_id='owned:birth',sources=(source,))
        with tempfile.TemporaryDirectory(prefix='sn-birth-owned-') as directory:
            root=Path(directory)
            work=create_workspace({'data.win':BytesIO(self.raw)},profile,root/'work',assets,formats,
                                  context=NativePackageContext('ja','en'),reserve_bytes=0)
            self.assertEqual(len(work.manifest['assets']),1)
            same=export_workspace(work.root,root/'same',assets,formats,reserve_bytes=0)
            self.assertEqual((same.root/'data.win').read_bytes(),self.raw)
            frame=work.manifest['assets'][0]['frames'][0]
            edited=export_workspace(work.root,root/'edited',assets,formats,
                                    image_replacements={frame['image_path']:uniform()},reserve_bytes=0)
            changed=(edited.root/'data.win').read_bytes();self.assertNotEqual(changed,self.raw)
            start,size,_=self.slots[0]
            self.assertEqual((changed[:start],changed[start+size:]),(self.raw[:start],self.raw[start+size:]))
            fresh_profile=replace(profile,sources=(replace(source,sha256=sha256(changed).hexdigest()),))
            fresh=create_workspace({'data.win':BytesIO(changed)},fresh_profile,root/'fresh',assets,formats,
                                   context=NativePackageContext('ja','en'),reserve_bytes=0)
            self.assertEqual((fresh.root/fresh.manifest['assets'][0]['frames'][0]['image_path']).read_bytes(),uniform())
            delta,applied=BytesIO(),BytesIO()
            encode(BytesIO(self.raw),BytesIO(changed),delta,original_size=len(self.raw),output_size=len(changed))
            decode(BytesIO(self.raw),BytesIO(delta.getvalue()),applied,original_size=len(self.raw),output_size=len(changed))
            self.assertEqual(applied.getvalue(),changed)

    def test_bad_output_streams_and_callback_revalidation(self):
        for method in ('read_member','read_members','rebuild'):
            first=BytesIO(b'preserve');first.seek(0);second=BytesIO();second.seek(3)
            third=BytesIO(b'preserve');third.seek(4)
            for output in (first,second,third):
                before,position=output.getvalue(),output.tell()
                @contextmanager
                def opened(key):yield output
                with self.subTest(method=method,position=position),self.assertRaises(GameAssetError) as error:
                    if method=='read_member':self.codec.read_member(BytesIO(self.raw),self.index,'texture-0',output,self.cfg)
                    elif method=='read_members':self.codec.read_members(BytesIO(self.raw),self.index,('texture-0',),opened,self.cfg)
                    else:self.codec.rebuild(BytesIO(self.raw),self.index,{},output,self.cfg)
                self.assertEqual(error.exception.code,'stream')
                self.assertEqual((output.getvalue(),output.tell()),(before,position))
        out=BytesIO();state={'opened':False,'changed':False}
        def callback():
            if state['opened'] and not state['changed']:
                out.write(b'callback-owned');out.seek(0);state['changed']=True
        @contextmanager
        def opened(key):state['opened']=True;yield out
        with self.assertRaises(GameAssetError):
            FixedPrefixArchive(check=callback).read_members(BytesIO(self.raw),self.index,('texture-0',),opened,self.cfg)
        self.assertEqual(out.getvalue(),b'callback-owned')
        out=BytesIO();fired=[]
        def during_rebuild():
            if not fired:out.write(b'callback-owned');out.seek(0);fired.append(True)
        with self.assertRaises(GameAssetError):
            FixedPrefixArchive(check=during_rebuild).rebuild(BytesIO(self.raw),self.index,{},out,self.cfg)
        self.assertEqual(out.getvalue(),b'callback-owned')

    def test_nonseekable_and_short_write_are_reported(self):
        class Nonseekable(BytesIO):
            def seek(self,*args):raise UnsupportedOperation('not seekable')
        class ShortWriter(BytesIO):
            def write(self,raw):return super().write(raw[:len(raw)//2])
        for method in ('read','rebuild'):
            for cls in (Nonseekable,ShortWriter):
                with self.subTest(method=method,output=cls.__name__),self.assertRaises(GameAssetError) as error:
                    if method=='read':self.codec.read_member(BytesIO(self.raw),self.index,'texture-0',cls(),self.cfg)
                    else:self.codec.rebuild(BytesIO(self.raw),self.index,{},cls(),self.cfg)
                self.assertEqual(error.exception.code,'stream')

    def test_ambiguous_padding_is_preserved_or_refused(self):
        start,size,png=self.slots[0];padded=fit_prefix(merge_idat(png,uniform()),size)
        self.assertTrue(any(kind==b'snPD' for kind,_,_ in png_info(padded)[3]))
        raw=self.raw[:start]+padded+self.raw[start+size:];index=self.codec.inspect(BytesIO(raw),self.cfg)
        image=FixedPrefixPNG();document=image.decode(padded,self.imagecfg)
        self.assertEqual(image.encode(document,{},self.imagecfg),padded)
        for replacements in ({},{'texture-0':BytesIO(padded)}):
            out=BytesIO();self.codec.rebuild(BytesIO(raw),index,replacements,out,self.cfg);self.assertEqual(out.getvalue(),raw)
        out=BytesIO()
        with self.assertRaises(GameAssetError) as error:self.codec.rebuild(BytesIO(raw),index,{'texture-0':BytesIO(png)},out,self.cfg)
        self.assertEqual(error.exception.code,'nonrepresentable');self.assertEqual(out.getvalue(),b'')
        with self.assertRaises(GameAssetError) as error:image.encode(document,{'0':noise()},self.imagecfg)
        self.assertEqual(error.exception.code,'nonrepresentable')

if __name__=='__main__':unittest.main(verbosity=2)
