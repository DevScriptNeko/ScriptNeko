# SPDX-License-Identifier: GPL-3.0-only
"""Owned complete SDK group: streaming BC promotion and maintained catalogue."""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json
from plugins.vn_unity_container.investigations_graphics_package import (
    InvestigationsGraphicsPackage,VARIANT,CATALOG,SETTINGS,PLAYER)
from plugins.vn_unity_container.investigations_storage import InvestigationsTextureBundle
from plugins.vn_unity_container.investigations_rgba_image import InvestigationsLosslessImage,UNITY,VARIANT as IMAGE
from plugins.vn_unity_container.investigations_catalog import Catalog
from plugins.vn_unity_container.extended_bundle import VARIANT as BUNDLE
from plugins.vn_unity_container.bc7 import two_color_block
from scriptneko.sdk import GameAssetError,NativePackageContext,profile_from_dict,encode_rgba_png,decode_png_rgba
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources
from tests.test_rewrite_unity_serialized import fixture as serialized,texture
from tests.test_rewrite_unityfs import fixture as bundle
from tests.test_investigations_catalog import fixture as catalog_fixture

NAME='GK12_Data/StreamingAssets/aa/StandaloneWindows64/owned-a.bundle'
CONTEXT=NativePackageContext('en','pl')


class InvestigationsWholeGraphics(TestCase):
    def setUp(self):
        self.leaf=InvestigationsTextureBundle();cfg={'variant':self.leaf.variant}
        pixels=two_color_block(bytes((0,0,0,255))*16)
        body=texture(native_format=25,width=4,height=4,pixels=pixels,streamed=True,
                     offset=0,resource='archive:/CAB-owned/CAB-owned.resS',unity_version=UNITY)
        cab,_,_=serialized([(9,28,body),(7,1,b'Owned opaque object')],version=22,unity_version=UNITY)
        raw=bundle([('CAB-owned',cab),('CAB-owned.resS',pixels+b'Owned opaque prefix')],
            format_version=8,engine=UNITY,metadata_method=3,block_method=3,extra_flags=0x200,node_flags={0:4,1:0})
        source=BytesIO(raw);index=self.leaf.inspect(source,cfg)
        crc=self.leaf.bundle.virtual_crc32(source,index.state.bundle_index,{'variant':BUNDLE});self.assertNotEqual(crc,0)
        catalog=Catalog(catalog_fixture()).update({'owned-a.bundle':(crc,len(raw))})
        settings={'m_AddressablesVersion':'1.21.19','m_buildTarget':'StandaloneWindows64','m_IsLocalCatalogInBundle':False,
            'm_ExtraInitializationData':[],'m_CatalogLocations':[{'m_InternalId':'{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.json',
            'm_Provider':'UnityEngine.AddressableAssets.ResourceProviders.ContentCatalogProvider','m_Dependencies':[]}]}
        self.originals={NAME:raw,CATALOG:catalog,SETTINGS:json.dumps(settings).encode(),PLAYER:b'Owned nonexecutable loader fixture'}
        scope={'groups':[{'kind':'bundle','name':NAME,'files':[NAME],'images':1}],
               'readonly':{n:sha256(self.originals[n]).hexdigest() for n in (SETTINGS,PLAYER)}}
        class OwnedPackage(InvestigationsGraphicsPackage):
            expected_groups=1;expected_files=4
            @classmethod
            def load_scope(cls):return scope
        self.codec=OwnedPackage();self.assets=GameAssetRegistry();self.formats=FormatRegistry()
        self.assets.register_package_codec(self.codec);self.assets.register_image_codec(InvestigationsLosslessImage())
        self.profile=profile_from_dict({'profile_id':'owned_investigations:graphics','version':'1.0.0',
            'name':'Owned graphics and catalogue','engine':'Owned Unity2022 fixture','edition':'Owned fixture',
            'sources':[{'name':NAME,'package':{'codec_id':self.codec.codec_id,'version':'1.0.0','config':{'variant':VARIANT}},
                        'files':[{'name':n,'sha256':sha256(b).hexdigest()} for n,b in self.originals.items()],
                        'rules':[{'pattern':'*','kind':'image','codec':{'codec_id':InvestigationsLosslessImage.codec_id,
                            'version':'1.0.0','config':{'variant':IMAGE,'unity_version':UNITY}}}]}]})

    def streams(self):return {name:BytesIO(body) for name,body in self.originals.items()}

    def test_sdk_noop_mixed_export_fresh_native_stream_and_crc(self):
        with TemporaryDirectory() as temporary:
            root=Path(temporary);work=create_workspace(self.streams(),self.profile,root/'work',self.assets,self.formats,
                context=CONTEXT,import_kinds=['image'],reserve_bytes=0)
            unchanged=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
            for name,body in self.originals.items():self.assertEqual((unchanged.root/name).read_bytes(),body)
            asset,=work.manifest['assets'];frame,=asset['frames'];pixels=bytes((211,37,113,157))*16
            result=export_workspace(work.root,root/'edited',self.assets,self.formats,
                image_replacements={frame['image_path']:encode_rgba_png(4,4,pixels)},reserve_bytes=0)
            for name in (SETTINGS,PLAYER):self.assertEqual((result.root/name).read_bytes(),self.originals[name])
            with ExitStack() as opened:
                streams={name:opened.enter_context((result.root/name).open('rb')) for name in self.originals}
                index=self.codec.inspect(streams,{'variant':VARIANT},context=CONTEXT)
                output=BytesIO();self.codec.read_member(streams,index,index.members[0].key,output,{'variant':VARIANT},context=CONTEXT)
                fresh=InvestigationsLosslessImage().decode(output.getvalue(),{'variant':IMAGE,'unity_version':UNITY})
                self.assertEqual(decode_png_rgba(fresh.frames[0].png)[2],pixels)
                child=index.state.children[0];native=child.state.groups[0].texture_index.members[0].state.layout
                self.assertEqual(native.native_format,4);self.assertEqual(native.stream_path,'archive:/CAB-owned/CAB-owned.resS')
                self.assertGreater(native.stream_offset,0)
                catalogue=Catalog((result.root/CATALOG).read_bytes());target=catalogue.targets(['owned-a.bundle'])['owned-a.bundle']
                actual=self.leaf.bundle.virtual_crc32(streams[NAME],child.state.bundle_index,{'variant':BUNDLE})
                self.assertEqual(target.crc,actual);self.assertNotEqual(actual,0)
                self.assertEqual(target.size,(result.root/NAME).stat().st_size)
                self.assertTrue(catalogue.extra.startswith(Catalog(self.originals[CATALOG]).extra))

    def test_inseparable_catalogue_and_loader_closure_cannot_be_omitted(self):
        for missing in (CATALOG,SETTINGS,PLAYER):
            streams=self.streams();del streams[missing]
            with self.assertRaises(GameAssetError):self.codec.inspect(streams,{'variant':VARIANT},context=CONTEXT)
        with self.assertRaises(GameAssetError):
            inspect_sources({NAME:BytesIO(self.originals[NAME])},self.profile,self.assets,
                context=CONTEXT,selected_sources=[NAME],import_kinds=['image'])

    def test_source_crc_mismatch_and_loader_change_refused(self):
        streams=self.streams();streams[CATALOG]=BytesIO(Catalog(self.originals[CATALOG]).update({'owned-a.bundle':(1,len(self.originals[NAME]))}))
        with self.assertRaises(GameAssetError):self.codec.inspect(streams,{'variant':VARIANT},context=CONTEXT)
        streams=self.streams();streams[PLAYER]=BytesIO(b'Wrong loader')
        with self.assertRaises(GameAssetError):self.codec.inspect(streams,{'variant':VARIANT},context=CONTEXT)
