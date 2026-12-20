"""Owned pixels and metadata for opt-in native SDL_image PNG promotion."""
from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO
from types import MappingProxyType
import struct
import unittest
from PIL import Image, ImageDraw, ImageCms
from plugins.vn_renpy_container.jpeg_png import RenpyJpegPng, CONFIG, PNG, jpeg_metadata
from plugins.vn_renpy_container.raster import RenpyRasterCodec
from scriptneko.sdk import GameAssetError, decode_png_rgba
from scriptneko.sdk import PluginContext, NativePackageContext, profile_from_dict
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from tests.test_rewrite_renpy_container import fixture as archive
from tempfile import TemporaryDirectory
from pathlib import Path
from hashlib import sha256


def jpeg(**options):
    output=BytesIO()
    with Image.new('RGB',(80,48),(71,93,125)) as image:
        image.save(output,format='JPEG',**options)
    return output.getvalue()


def edit(frame):
    with Image.open(BytesIO(frame.png)) as original:
        image=original.convert('RGBA')
    draw=ImageDraw.Draw(image)
    draw.rectangle((2,2,45,30),fill=(217,37,113,255))
    draw.text((4,5),'Owned 17',fill=(13,241,79,255))
    output=BytesIO();image.save(output,format='PNG')
    pixels=image.tobytes();image.close()
    return output.getvalue(),pixels


def private_metadata(raw):
    position=8
    while position<len(raw):
        size=struct.unpack_from('>I',raw,position)[0]
        kind=raw[position+4:position+8]
        if kind==b'snJm':return raw[position+8:position+8+size]
        position+=12+size
    raise AssertionError('Missing preserved JPEG metadata chunk')


class Promotion(unittest.TestCase):
    def setUp(self):self.codec=RenpyJpegPng()

    def test_arbitrary_opaque_glyph_exact_pixels_and_followup(self):
        raw=jpeg(progressive=True);doc=self.codec.decode(raw,CONFIG)
        self.assertEqual(self.codec.encode(doc,{},CONFIG),raw)
        target,pixels=edit(doc.frames[0])
        result=self.codec.encode(doc,{doc.frames[0].frame_id:target},CONFIG)
        self.assertTrue(result.startswith(PNG))
        self.assertEqual(decode_png_rgba(result),(80,48,pixels))
        promoted=self.codec.decode(result,CONFIG)
        self.assertEqual(self.codec.encode(promoted,{},CONFIG),result)
        with Image.open(BytesIO(target)) as image:
            image.putpixel((0,0),(1,2,3,255));out=BytesIO();image.save(out,format='PNG')
            expected=image.tobytes()
        final=self.codec.encode(promoted,{promoted.frames[0].frame_id:out.getvalue()},CONFIG)
        self.assertEqual(decode_png_rgba(final)[2],expected)
        self.assertEqual(private_metadata(final),jpeg_metadata(raw))
        old=RenpyRasterCodec();old_doc=old.decode(raw,{'format':'jpeg'})
        with self.assertRaises(GameAssetError):
            old.encode(old_doc,{old_doc.frames[0].frame_id:target},{'format':'jpeg'})

    def test_exact_app_metadata_and_standard_exif_icc_density_comment(self):
        exif=Image.Exif();exif[274]=1;exif[315]='Owned test author'
        icc=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
        raw=jpeg(exif=exif,icc_profile=icc,dpi=(144,144),comment=b'Owned comment')
        opaque=b'Owned non-executable XMP payload\x00\xff'
        raw=raw[:2]+b'\xff\xed'+struct.pack('>H',len(opaque)+2)+opaque+raw[2:]+b'\0\0'
        doc=self.codec.decode(raw,CONFIG);target,pixels=edit(doc.frames[0])
        result=self.codec.encode(doc,{doc.frames[0].frame_id:target},CONFIG)
        self.assertEqual(decode_png_rgba(result)[2],pixels)
        with Image.open(BytesIO(result)) as image:
            self.assertEqual(image.info['icc_profile'],icc)
            self.assertEqual(image.getexif()[315],'Owned test author')
            self.assertEqual(image.getexif()[274],1)
            self.assertAlmostEqual(image.info['dpi'][0],144,places=1)
            self.assertEqual(image.info['Comment'],'Owned comment')
        self.assertEqual(private_metadata(result),jpeg_metadata(raw))

    def test_orientation_and_opaque_trailer_refused_only_for_edits(self):
        exif=Image.Exif();exif[274]=6
        for raw in (jpeg(exif=exif),jpeg()+b'Unknown trailer'):
            doc=self.codec.decode(raw,CONFIG)
            self.assertEqual(self.codec.encode(doc,{},CONFIG),raw)
            target,_=edit(doc.frames[0])
            with self.assertRaises(GameAssetError):
                self.codec.encode(doc,{doc.frames[0].frame_id:target},CONFIG)

    def test_exif_rational_density_without_jfif_is_preserved(self):
        exif=Image.Exif();exif[274]=1;exif[282]=72;exif[283]=72;exif[296]=2
        raw=jpeg(exif=exif)
        self.assertEqual(raw[2:4],b'\xff\xe0')
        raw=raw[:2]+raw[4+struct.unpack_from('>H',raw,4)[0]:]
        doc=self.codec.decode(raw,CONFIG);target,pixels=edit(doc.frames[0])
        result=self.codec.encode(doc,{doc.frames[0].frame_id:target},CONFIG)
        self.assertEqual(decode_png_rgba(result)[2],pixels)
        with Image.open(BytesIO(result)) as image:self.assertAlmostEqual(image.info['dpi'][0],72,places=1)

    def test_alpha_size_snapshot_and_mapping_mutation_rejected(self):
        doc=self.codec.decode(jpeg(),CONFIG);target,_=edit(doc.frames[0]);frame=doc.frames[0]
        for wrong in (replace(doc,codec_id='other:raster'),replace(doc,state={}),
                      replace(doc,frames=(replace(frame,state=MappingProxyType(dict(frame.state,x=1))),))):
            with self.assertRaises(GameAssetError):self.codec.encode(wrong,{},CONFIG)
        for size,alpha in (((80,48),7),((1,1),255)):
            with Image.new('RGBA',size,(1,2,3,alpha)) as image:
                out=BytesIO();image.save(out,format='PNG')
            with self.assertRaises(GameAssetError):self.codec.encode(doc,{frame.frame_id:out.getvalue()},CONFIG)
        class Mutating(Mapping):
            def __len__(self):return 1
            def __iter__(self):return iter([frame.frame_id])
            def __getitem__(self,key):return target
            def items(self):return [(frame.frame_id,target),(frame.frame_id,target)]
        with self.assertRaises(GameAssetError):self.codec.encode(doc,Mutating(),CONFIG)

    def test_sdk_rpa_host_keeps_jpg_member_and_other_native_bytes(self):
        raw=jpeg();native=archive([('owned/picture.jpg',raw),('opaque.bin',b'Owned opaque bytes')])
        profile=profile_from_dict({'profile_id':'owned_renpy:jpeg','version':'1.0.0',
            'name':'Owned promotion','engine':'Qualified SDL_image loader','edition':'Owned fixture',
            'sources':[{'name':'game/owned.rpa','sha256':sha256(native).hexdigest(),
                'archive':{'codec_id':'vn_renpy_container:rpa3-py2','version':'1.0.0',
                           'config':{'variant':'rpa-3.0-python2-single-segment-v1'}},
                'rules':[{'pattern':'*.jpg','kind':'image','codec':{
                    'codec_id':self.codec.codec_id,'version':self.codec.version,'config':CONFIG}}]}]})
        ctx=PluginContext('vn_renpy_container');setup(ctx);assets,formats=GameAssetRegistry(),FormatRegistry()
        for c in ctx.archive_codecs.values():assets.register_archive_codec(c)
        for c in ctx.image_codecs.values():assets.register_image_codec(c)
        with TemporaryDirectory() as temporary:
            root=Path(temporary);work=create_workspace({'game/owned.rpa':BytesIO(native)},profile,
                root/'work',assets,formats,context=NativePackageContext('en','pl'),import_kinds=['image'],reserve_bytes=0)
            noop=export_workspace(work.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((noop.root/'game/owned.rpa').read_bytes(),native)
            frame=work.manifest['assets'][0]['frames'][0]
            target,pixels=edit(self.codec.decode(raw,CONFIG).frames[0])
            output=export_workspace(work.root,root/'changed',assets,formats,
                image_replacements={frame['image_path']:target},reserve_bytes=0)
            c=assets.get_archive_codec('vn_renpy_container:rpa3-py2','1.0.0')
            with (output.root/'game/owned.rpa').open('rb') as stream:
                index=c.inspect(stream,{'variant':'rpa-3.0-python2-single-segment-v1'})
                for member in index.members:
                    body=BytesIO();c.read_member(stream,index,member.key,body,{'variant':'rpa-3.0-python2-single-segment-v1'})
                    if member.name=='owned/picture.jpg':
                        self.assertTrue(body.getvalue().startswith(PNG))
                        self.assertEqual(decode_png_rgba(body.getvalue())[2],pixels)
                        fresh=self.codec.decode(body.getvalue(),CONFIG)
                        self.assertEqual(decode_png_rgba(fresh.frames[0].png)[2],pixels)
                    else:self.assertEqual(body.getvalue(),b'Owned opaque bytes')


if __name__=='__main__':unittest.main()
