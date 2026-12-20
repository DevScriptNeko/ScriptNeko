"""Owned five-file closure; native image/text edits and absent loader deltas."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import unittest
from PIL import Image
from plugins.vn_renpy_container.loader_package import QualifiedImageLoaderPackage,LOADERS,CID
from plugins.vn_renpy_container.jpeg_png import CONFIG,VARIANT,PNG
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources
from scriptneko.sdk import GameAssetError,PluginContext,NativePackageContext,profile_from_dict,decode_png_rgba,encode_rgba_png
from scriptneko.game_patches.package_build import create_package
from scriptneko.game_patches.reader import load_release
from scriptneko.game_patches.embedded import inspect_executable
from tests.test_rewrite_renpy_container import fixture as archive
from tests.test_rewrite_rpyc import fixture,say,text
from tests.test_game_patches import evidence,fingerprint,synthetic_runtime,FIXTURE_LICENSE

CONTEXT=NativePackageContext('en','pl')
DIALECT='rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4'


class LoaderClosure(unittest.TestCase):
    def setUp(self):
        self.loaders={name:b'Owned inert loader fixture '+str(i).encode() for i,name in enumerate(LOADERS)}
        pins={name:sha256(raw).hexdigest() for name,raw in self.loaders.items()}
        self.enterContext(patch('plugins.vn_renpy_container.loader_package.LOADERS',pins))
        out=BytesIO();Image.new('RGB',(2,2),(12,34,56)).save(out,'JPEG')
        self.rpyc=fixture([say(text('Owned line'),who='owned_actor')],variant=DIALECT)
        raw=archive([('owned.jpg',out.getvalue()),('owned.rpyc',self.rpyc),('opaque.bin',b'Owned opaque')])
        self.raw={'game/images.rpa':raw,**self.loaders}
        self.config={'variant':VARIANT,'archive_file':'game/images.rpa'}
        self.profile=profile_from_dict({'profile_id':'owned_renpy:loader','version':'1.0.0','name':'Owned closure',
            'engine':'Qualified image loader','edition':'Owned fixture','sources':[{'name':'game/images.rpa',
                'package':{'codec_id':CID,'version':'1.0.0','config':self.config},
                'files':[{'name':name,'sha256':sha256(body).hexdigest()} for name,body in self.raw.items()],
                'rules':[{'pattern':'*.jpg','kind':'image','codec':{'codec_id':'vn_renpy_container:jpeg-png-lossless','version':'1.0.0','config':CONFIG}},
                    {'pattern':'*.rpyc','kind':'dialogue','codec':{'codec_id':'vn_renpy_container:rpyc-editable','version':'1.0.0','config':{'variant':DIALECT}}}]}]})
        ctx=PluginContext('vn_renpy_container');setup(ctx);self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
        for attr,register in [('archive_codecs',self.assets.register_archive_codec),('package_codecs',self.assets.register_package_codec),('image_codecs',self.assets.register_image_codec),('formats',self.formats.register)]:
            for codec in getattr(ctx,attr).values():register(codec)

    def streams(self):return {name:BytesIO(raw) for name,raw in self.raw.items()}

    def test_cannot_import_rpa_without_loader_dependencies_or_wrong_vendor(self):
        with self.assertRaises(GameAssetError):
            inspect_sources({'game/images.rpa':BytesIO(self.raw['game/images.rpa'])},self.profile,self.assets,
                context=CONTEXT,selected_sources=['game/images.rpa'])
        codec=QualifiedImageLoaderPackage();streams=self.streams()
        streams[next(iter(self.loaders))]=BytesIO(b'Wrong vendor loader')
        with self.assertRaises(GameAssetError):codec.inspect(streams,self.config,context=CONTEXT)

    def test_batch_callbacks_cannot_change_loader_and_alias_outputs_refused(self):
        codec=QualifiedImageLoaderPackage();streams=self.streams();index=codec.inspect(streams,self.config,context=CONTEXT)
        @contextmanager
        def changed_loader(_key):
            output=BytesIO();yield output
            stream=streams[next(iter(self.loaders))];stream.seek(0);stream.write(b'!')
        with self.assertRaises(GameAssetError):codec.read_members(streams,index,(index.members[0].key,),changed_loader,self.config,context=CONTEXT)
        streams=self.streams();index=codec.inspect(streams,self.config,context=CONTEXT)
        with self.assertRaises(GameAssetError):codec.read_member(streams,index,index.members[0].key,streams[next(iter(self.loaders))],self.config,context=CONTEXT)
        wrong=replace(index,codec_id='owned:foreign')
        with self.assertRaises(GameAssetError):codec.read_member(streams,wrong,index.members[0].key,BytesIO(),self.config,context=CONTEXT)

    def test_full_mixed_sdk_native_roundtrip_and_patch_has_no_loader_payload(self):
        with TemporaryDirectory() as temporary:
            root=Path(temporary)
            work=create_workspace(self.streams(),self.profile,root/'work',self.assets,self.formats,
                context=CONTEXT,import_kinds=['dialogue','image'],reserve_bytes=0)
            noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
            for name,raw in self.raw.items():self.assertEqual((noop.root/name).read_bytes(),raw)
            dialogue=next(a for a in work.manifest['assets'] if a['kind']=='dialogue')
            image=next(a for a in work.manifest['assets'] if a['kind']=='image')
            document=self.formats.parse('vn_renpy_container:rpyc-editable',self.rpyc,{'variant':DIALECT})
            edited=self.formats.render(document,{document.units[0].key:'Owned changed line'},{'variant':DIALECT})
            pixels=b'\xd9\x25\x71\xff'*4;png=encode_rgba_png(2,2,pixels)
            output=export_workspace(work.root,root/'edited',self.assets,self.formats,
                document_replacements={dialogue['document_path']:edited},image_replacements={image['frames'][0]['image_path']:png},reserve_bytes=0)
            for name,raw in self.loaders.items():self.assertEqual((output.root/name).read_bytes(),raw)
            codec=QualifiedImageLoaderPackage();streams={name:(output.root/name).open('rb') for name in self.raw}
            try:
                index=codec.inspect(streams,self.config,context=CONTEXT)
                for member in index.members:
                    body=BytesIO();codec.read_member(streams,index,member.key,body,self.config,context=CONTEXT)
                    if member.name=='owned.jpg':self.assertTrue(body.getvalue().startswith(PNG));self.assertEqual(decode_png_rgba(body.getvalue())[2],pixels)
                    elif member.name=='owned.rpyc':
                        fresh=self.formats.parse('vn_renpy_container:rpyc-editable',body.getvalue(),{'variant':DIALECT})
                        self.assertEqual((fresh.units[0].source,fresh.units[0].speaker),('Owned changed line','owned_actor'))
                    else:self.assertEqual(body.getvalue(),b'Owned opaque')
            finally:
                for stream in streams.values():stream.close()
            originals={};outputs=[]
            for i,(name,raw) in enumerate(self.raw.items()):
                original=root/('original-'+str(i));original.write_bytes(raw);originals[name]=original
                changed=output.root/name;outputs.append({'name':name,'path':changed,**evidence(changed.read_bytes())})
            plan=fingerprint({'schema_version':1,'project_id':'a'*32,'source_import_id':'b'*32,
                'files':[{'name':name,'path':name,**evidence(raw)} for name,raw in self.raw.items()]})
            runtime=root/'runtime.exe';runtime.write_bytes(synthetic_runtime());destination=root/'patch.zip'
            with patch('scriptneko.game_patches.package_build.runtime_resource',return_value=(runtime,evidence(runtime.read_bytes()))),patch('scriptneko.game_patches.package_build._runtime_notice',return_value=FIXTURE_LICENSE):
                result=create_package(destination,plan=plan,outputs=outputs,originals=originals,
                    profile={'profile_id':self.profile.profile_id,'version':'1.0.0','name':'Owned closure','engine':'Owned'},locale='en',branding={'title':'Owned release','version':'1.0'})
            with ZipFile(destination) as zipped:
                self.assertEqual(set(zipped.namelist()),{'README.txt','ScriptNekoPatcher.exe'})
                executable=root/'patch.exe';executable.write_bytes(zipped.read('ScriptNekoPatcher.exe'))
            release=load_release(executable);self.assertEqual(result['changed_files'],1)
            self.assertEqual(set(inspect_executable(executable)),{'patch.json','payload/0000.snd'})
            for item in release['files']:
                if item['name'] in self.loaders:self.assertIsNone(item['payload'])
