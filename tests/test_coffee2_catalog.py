# SPDX-License-Identifier: GPL-3.0-only
import base64,json
from struct import pack,pack_into
from unittest import TestCase
from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container.coffee2_catalog import Coffee2Catalog,make_template
from plugins.vn_unity_container.investigations_catalog import ASSEMBLY,OPTIONS,PROVIDER,PREFIX


def fixture():
    def option(name,crc,hash_value):
        value={'m_Hash':hash_value,'m_Crc':crc,'m_Timeout':0,'m_ChunkedTransfer':False,'m_RedirectLimit':-1,'m_RetryCount':0,'m_BundleName':name,'m_AssetLoadMode':0,'m_BundleSize':17,'m_UseCrcForCachedBundles':False,'m_UseUWRForLocalBundles':False,'m_ClearOtherCachedVersionsWhenLoaded':False};raw=json.dumps(value).encode('utf-16le');return b'\x07'+bytes([len(ASSEMBLY)])+ASSEMBLY.encode()+bytes([len(OPTIONS)])+OPTIONS.encode()+pack('<i',len(raw))+raw
    first=option('owned-a',17,'a'*32);extra=first+option('owned-b',0,'');entries=pack('<i',3)+pack('<7i',0,0,-1,0,0,0,0)+pack('<7i',1,0,-1,0,len(first),0,0)+pack('<7i',2,1,-1,0,-1,0,0)
    value={'m_InternalIdPrefixes':[],'m_InternalIds':[PREFIX+'Folder/owned-a.bundle',PREFIX+'Other/owned-b.bundle','Opaque owned resource'],'m_ProviderIds':[PROVIDER,'Owned.OpaqueProvider'],'m_ResourceProviderData':[{'m_Id':PROVIDER,'m_ObjectType':{'m_AssemblyName':ASSEMBLY,'m_ClassName':PROVIDER},'m_Data':''}],'m_resourceTypes':[{'m_AssemblyName':ASSEMBLY,'m_ClassName':'UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource'}],'m_EntryDataString':base64.b64encode(entries).decode(),'m_ExtraDataString':base64.b64encode(extra).decode(),'opaque':'owned native metadata'}
    return json.dumps(value,indent=2).encode()


class Coffee2CatalogTests(TestCase):
    def test_append_twice_preserves_all_original_metadata_and_other_locations(self):
        raw=fixture();template=make_template(raw,'Folder/owned-a.bundle');before=Coffee2Catalog(raw,template);self.assertEqual(before.update(17,17),raw);first=before.update(4294967291,1000000000);middle=Coffee2Catalog(first,template);updated=middle.update(123456789,2000000000);after=Coffee2Catalog(updated,template)
        self.assertEqual((after.crc,after.size),(123456789,2000000000));self.assertTrue(after.wire.extra.startswith(before.wire.extra));self.assertTrue(after.wire.extra.startswith(middle.wire.extra))
        self.assertEqual(before.wire.rows[1:],after.wire.rows[1:]);self.assertEqual(before.wire.rows[0][:4],after.wire.rows[0][:4]);self.assertEqual(before.wire.rows[0][5:],after.wire.rows[0][5:])
        for key,value in before.wire.value.items():
            if key not in('m_EntryDataString','m_ExtraDataString'):self.assertEqual(after.wire.value[key],value)
        self.assertEqual(after.active['options']['m_Hash'],'a'*32)

    def test_crc_cannot_be_disabled_or_unrelated_values_modified(self):
        raw=fixture();template=make_template(raw,'Folder/owned-a.bundle');catalog=Coffee2Catalog(raw,template)
        for crc,size in((0,18),(True,18),(1,-1),(0x100000000,18)):
            with self.assertRaises(GameAssetError):catalog.update(crc,size)
        value=dict(catalog.wire.value);value['opaque']='changed'
        with self.assertRaises(GameAssetError):Coffee2Catalog(json.dumps(value).encode(),template)
        value=dict(catalog.wire.value);extra=bytearray(catalog.wire.extra);extra[30]^=1;value['m_ExtraDataString']=base64.b64encode(extra).decode()
        with self.assertRaises(GameAssetError):Coffee2Catalog(json.dumps(value).encode(),template)

    def test_unrelated_pointer_changes_partial_records_and_redirects_refused(self):
        raw=fixture();template=make_template(raw,'Folder/owned-a.bundle');catalog=Coffee2Catalog(raw,template)
        for ordinal,offset in((0,2),(1,0)):
            value=dict(catalog.wire.value);entries=bytearray(catalog.wire.entries);pack_into('<i',entries,4+ordinal*28+16,offset);value['m_EntryDataString']=base64.b64encode(entries).decode()
            with self.assertRaises(GameAssetError):Coffee2Catalog(json.dumps(value).encode(),template)
        value=dict(catalog.wire.value);value['m_ExtraDataString']=base64.b64encode(catalog.wire.extra+b'bad').decode()
        with self.assertRaises(GameAssetError):Coffee2Catalog(json.dumps(value).encode(),template)
