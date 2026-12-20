# SPDX-License-Identifier: GPL-3.0-only
"""Owned native catalogues; append relocation preserves enabled CRC checks."""
from struct import pack,pack_into
from unittest import TestCase
import base64,json
from plugins.vn_unity_container.investigations_catalog import Catalog,ASSEMBLY,OPTIONS,PROVIDER,PREFIX,validate_settings
from scriptneko.sdk import GameAssetError


def option(name,crc,size=17):
    data={'m_Hash':'a'*32,'m_Crc':crc,'m_Timeout':0,'m_ChunkedTransfer':False,'m_RedirectLimit':-1,
          'm_RetryCount':0,'m_BundleName':name,'m_AssetLoadMode':0,'m_BundleSize':size,
          'm_UseCrcForCachedBundles':True,'m_UseUWRForLocalBundles':False,'m_ClearOtherCachedVersionsWhenLoaded':False}
    raw=json.dumps(data,separators=(',',':')).encode('utf-16le')
    return b'\x07'+bytes([len(ASSEMBLY)])+ASSEMBLY.encode()+bytes([len(OPTIONS)])+OPTIONS.encode()+pack('<i',len(raw))+raw


def fixture():
    first=option('owned-a',17);extra=first+option('owned-b',0)
    entries=pack('<i',3)+pack('<7i',0,0,-1,0,0,0,0)+pack('<7i',1,0,-1,0,len(first),0,0)+pack('<7i',2,1,-1,0,-1,0,0)
    value={'m_InternalIdPrefixes':[],'m_InternalIds':[PREFIX+'owned-a.bundle',PREFIX+'owned-b.bundle','Opaque owned resource'],
           'm_ProviderIds':[PROVIDER,'Owned.OpaqueProvider'],
           'm_ResourceProviderData':[{'m_Id':PROVIDER,'m_ObjectType':{'m_AssemblyName':ASSEMBLY,'m_ClassName':PROVIDER},'m_Data':''}],
           'm_resourceTypes':[{'m_AssemblyName':ASSEMBLY,'m_ClassName':'UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource'}],
           'm_EntryDataString':base64.b64encode(entries).decode(),'m_ExtraDataString':base64.b64encode(extra).decode(),
           'owned_opaque_field':'Preserved opaque metadata 日本語','m_KeyDataString':'unchanged native key data'}
    return json.dumps(value,ensure_ascii=False,indent=2).encode('utf8')


class InvestigationsCatalog(TestCase):
    def test_native_locale_parentheses_are_basenames_but_paths_are_not(self):
        value=Catalog(fixture()).value
        name='localization-assets-english(en)_assets_all_owned.bundle'
        value['m_InternalIds'][0]=PREFIX+name
        catalog=Catalog(json.dumps(value).encode())
        self.assertEqual(catalog.targets([name])[name].crc,17)
        for wrong in ('../'+name,'folder/'+name,'folder\\'+name):
            with self.assertRaises(GameAssetError):catalog.targets([wrong])

    def test_append_changed_options_keep_all_old_bytes_and_relocate_one_pointer(self):
        raw=fixture();before=Catalog(raw);old=before.targets(['owned-a.bundle','owned-b.bundle'])
        self.assertEqual(before.update({}),raw)
        self.assertEqual(before.update({'owned-a.bundle':(17,17)}),raw)
        result=before.update({'owned-a.bundle':(4294967291,10000000000)})
        after=Catalog(result);new=after.targets(['owned-a.bundle','owned-b.bundle'])
        self.assertEqual((new['owned-a.bundle'].crc,new['owned-a.bundle'].size),(4294967291,10000000000))
        self.assertEqual(after.extra[:len(before.extra)],before.extra)
        self.assertEqual(new['owned-a.bundle'].data_offset,len(before.extra))
        self.assertEqual(new['owned-b.bundle'],old['owned-b.bundle'])
        for ordinal,(oldrow,newrow) in enumerate(zip(before.rows,after.rows,strict=True)):
            self.assertEqual(oldrow[:4],newrow[:4]);self.assertEqual(oldrow[5:],newrow[5:])
            if ordinal!=old['owned-a.bundle'].entry:self.assertEqual(oldrow,newrow)
        for key,value in before.value.items():
            if key not in ('m_EntryDataString','m_ExtraDataString'):self.assertEqual(after.value[key],value)

    def test_active_crc_cannot_be_disabled_and_native_zero_is_not_promoted_to_a_check(self):
        catalog=Catalog(fixture())
        for changes in ({'owned-a.bundle':(0,20)},{'owned-b.bundle':(1,20)},
                        {'owned-a.bundle':(-1,20)},{'owned-a.bundle':(True,20)},
                        {'owned-a.bundle':(17,-1)},{'unknown.bundle':(1,20)}):
            with self.assertRaises(GameAssetError):catalog.update(changes)
        result=catalog.update({'owned-b.bundle':(0,25)})
        self.assertEqual(Catalog(result).targets(['owned-b.bundle'])['owned-b.bundle'].crc,0)

    def test_shared_options_wrong_provider_type_paths_and_native_data_bounds_refused(self):
        baseline=Catalog(fixture())
        value=dict(baseline.value);entry=bytearray(baseline.entries);pack_into('<i',entry,4+2*28+16,0)
        value['m_EntryDataString']=base64.b64encode(entry).decode()
        with self.assertRaises(GameAssetError):Catalog(json.dumps(value).encode()).targets(['owned-a.bundle'])
        for key,wrong in [('m_InternalIdPrefixes',['Unqualified']),('m_EntryDataString','bad!')]:
            value=dict(baseline.value);value[key]=wrong
            with self.assertRaises(GameAssetError):Catalog(json.dumps(value).encode())
        value=dict(baseline.value);value['m_resourceTypes']=[{'m_ClassName':'Wrong'}]
        with self.assertRaises(GameAssetError):Catalog(json.dumps(value).encode()).targets(['owned-a.bundle'])
        value=dict(baseline.value);value['m_InternalIds']=['https://owned.invalid/owned-a.bundle',*baseline.ids[1:]]
        with self.assertRaises(GameAssetError):Catalog(json.dumps(value).encode()).targets(['owned-a.bundle'])

    def test_source_duplicate_fields_and_unqualified_uwr_policy_refused(self):
        raw=fixture()
        with self.assertRaises(GameAssetError):Catalog(b'{"m_InternalIdPrefixes":[],"m_InternalIdPrefixes":[]}')
        before=Catalog(raw);extra=before.extra.replace('false'.encode('utf-16le'),'true '.encode('utf-16le'))
        value=dict(before.value);value['m_ExtraDataString']=base64.b64encode(extra).decode()
        with self.assertRaises(GameAssetError):Catalog(json.dumps(value).encode()).targets(['owned-a.bundle'])

    def test_settings_require_local_catalogue_without_external_hash_dependencies(self):
        settings={'m_AddressablesVersion':'1.21.19','m_buildTarget':'StandaloneWindows64',
                  'm_IsLocalCatalogInBundle':False,'m_ExtraInitializationData':[],
                  'm_CatalogLocations':[{'m_InternalId':'{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.json',
                   'm_Provider':'UnityEngine.AddressableAssets.ResourceProviders.ContentCatalogProvider','m_Dependencies':[]}]}
        self.assertEqual(validate_settings(json.dumps(settings).encode()),settings)
        for field,value in [('m_AddressablesVersion','2.0'),('m_IsLocalCatalogInBundle',True),('m_ExtraInitializationData',[{}])]:
            with self.assertRaises(GameAssetError):validate_settings(json.dumps(dict(settings,**{field:value})).encode())
        settings['m_CatalogLocations'][0]['m_Dependencies']=['owned.hash']
        with self.assertRaises(GameAssetError):validate_settings(json.dumps(settings).encode())
