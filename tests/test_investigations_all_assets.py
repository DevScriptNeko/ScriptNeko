# SPDX-License-Identifier: GPL-3.0-only
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from scriptneko.sdk import profile_from_dict,NativePackageContext,encode_rgba_png,decode_png_rgba,GameAssetError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from plugins.vn_unity_container.investigations_all_assets import InvestigationsAllAssets,VARIANT,EXE,METADATA
from plugins.vn_unity_container.investigations_compact import InvestigationsCompactImage,IMAGE_VARIANT
from plugins.vn_unity_container.investigations_compact_text import InvestigationsCompactText,VARIANT as TEXT
from plugins.vn_unity_container.investigations_catalog import Catalog
from plugins.vn_unity_container.investigations_graphics_package import CATALOG,PLAYER,SETTINGS
from plugins.vn_unity_container.investigations_rgba_image import UNITY
from tests import test_investigations_graphics_package as fixtures
from tests.test_investigations_qualified_text import fixture as message
from tests.test_rewrite_unity_serialized import fixture as serialized
from tests.test_rewrite_unityfs import fixture as bundle

NAME=fixtures.NAME
MESSAGE='GK12_Data/StreamingAssets/aa/StandaloneWindows64/owned-b.bundle'


class CompleteMixedNativeGroup(TestCase):
    package_type=InvestigationsAllAssets

    def test_sdk_mixed_images_messages_one_catalogue_and_four_readonly_runtime_files(self):
        owned=fixtures.InvestigationsWholeGraphics();owned.setUp();originals=dict(owned.originals)
        cab,_,_=serialized([(8,49,message('gk1'))],version=22,unity_version=UNITY)
        originals[MESSAGE]=bundle([('CAB-message',cab)],format_version=8,engine=UNITY,
            metadata_method=3,block_method=3,extra_flags=0x200,node_flags={0:4})
        originals[CATALOG]=Catalog(originals[CATALOG]).update({'owned-b.bundle':(0,len(originals[MESSAGE]))})
        originals[EXE]=b'Owned nonexecutable runtime identity';originals[METADATA]=b'Owned static metadata identity'
        scope={'groups':[dict(owned.codec.groups[0]),{'kind':'bundle','name':MESSAGE,'files':[MESSAGE],'images':1,'payload':'gk1'}],
            'readonly':{name:sha256(originals[name]).hexdigest() for name in (PLAYER,SETTINGS,EXE,METADATA)}}
        class Package(self.package_type):
            expected_groups=2;expected_files=7
            @classmethod
            def load_scope(cls):return scope
        package=Package();image=InvestigationsCompactImage();text=InvestigationsCompactText()
        registry=GameAssetRegistry();formats=FormatRegistry();registry.register_package_codec(package);registry.register_image_codec(image);formats.register(text)
        profile=profile_from_dict({'profile_id':'owned_investigations:all','version':'1.0.0','name':'Owned complete native group','engine':'Owned Unity fixture','edition':'Owned',
            'source_locales':['en'],'sources':[{'name':NAME,'package':{'codec_id':package.codec_id,'version':'1.0.0','config':{'variant':VARIANT}},
            'files':[{'name':n,'sha256':sha256(b).hexdigest()} for n,b in originals.items()],
            'rules':[{'pattern':'graphics-0001/*','kind':'dialogue','codec':{'codec_id':text.format_id,'version':'1.0.0','config':{'variant':TEXT,'game':'gk1'}}},
                {'pattern':'*','excludes':['graphics-0001/*'],'kind':'image','codec':{'codec_id':image.codec_id,'version':'1.0.0','config':{'variant':IMAGE_VARIANT,'unity_version':UNITY}}}]}]})
        def streams():return {name:BytesIO(raw) for name,raw in originals.items()}
        context=NativePackageContext('en','pl')
        for missing in (EXE,METADATA):
            wrong=streams();del wrong[missing]
            with self.assertRaises(GameAssetError):package.inspect(wrong,{'variant':VARIANT},context=context)
        with self.assertRaises(GameAssetError):package.inspect(streams(),{'variant':VARIANT},context=NativePackageContext('ja','pl'))
        with TemporaryDirectory() as temporary:
            root=Path(temporary);work=create_workspace(streams(),profile,root/'work',registry,formats,context=context,import_kinds=['dialogue','image'],reserve_bytes=0)
            noop=export_workspace(work.root,root/'noop',registry,formats,reserve_bytes=0)
            for name,raw in originals.items():self.assertEqual((noop.root/name).read_bytes(),raw)
            photo,= [a for a in work.manifest['assets'] if a['kind']=='image'];script,=[a for a in work.manifest['assets'] if a['kind']=='dialogue']
            cfg=script['codec']['config'];doc=text.parse((work.root/script['document_path']).read_bytes(),cfg)
            targets={u.key:'Owned new localized message' for u in doc.units};wanted=bytes((211,37,113,157))*16
            result=export_workspace(work.root,root/'mixed',registry,formats,reserve_bytes=0,
                document_replacements={script['document_path']:text.render(doc,targets,cfg)},
                image_replacements={photo['frames'][0]['image_path']:encode_rgba_png(4,4,wanted)})
            for name in (PLAYER,SETTINGS,EXE,METADATA):self.assertEqual((result.root/name).read_bytes(),originals[name])
            sources={name:BytesIO((result.root/name).read_bytes()) for name in originals};fresh=package.inspect(sources,{'variant':VARIANT},context=context)
            image_body=BytesIO();package.read_member(sources,fresh,photo['member_key'],image_body,{'variant':VARIANT},context=context)
            self.assertEqual(decode_png_rgba(image.decode(image_body.getvalue(),photo['codec']['config']).frames[0].png)[2],wanted)
            message_body=BytesIO();package.read_member(sources,fresh,script['member_key'],message_body,{'variant':VARIANT},context=context)
            self.assertEqual([u.source for u in text.parse(message_body.getvalue(),cfg).units],list(targets.values()))
            catalog=Catalog((result.root/CATALOG).read_bytes());checked=catalog.targets(['owned-a.bundle','owned-b.bundle'])
            self.assertNotEqual(checked['owned-a.bundle'].crc,0);self.assertEqual(checked['owned-b.bundle'].crc,0)
            for name,target in checked.items():
                self.assertEqual(target.size,(result.root/(NAME if name=='owned-a.bundle' else MESSAGE)).stat().st_size)
