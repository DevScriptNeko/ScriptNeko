from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
import zipfile

from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.project_packages import native_game_assets, PackageLimits, PackageError
from scriptneko.project_packages.archive import json_bytes, write_member
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GameProfile, GameSource, NativePackageContext
from tests.test_game_asset_workspace import ArchiveCodec, archive

from plugins.vn_hakuoki_system_text import system as smsg
from scriptneko.game_assets import workspace
from scriptneko.game_assets import profile_bundle as bundle

CODEC = smsg.CODEC_ID
CONFIG = {'variant': smsg.VARIANT}

def synthetic(values=('Native Japanese','Native Chinese','Ready %s#n#Icon[12]','Other Japanese','Other Chinese','Open')):
    offset=0
    parts=[]
    payload=[]
    for value in values:
        encoded=value.encode('utf-8')+b'\0'
        parts.append(pack('>I',offset))
        payload.append(encoded)
        offset+=len(encoded)
    return pack('>4s7I',b'SMSG',0,len(values)//3,0,32,32+len(parts)*4,0,0)+b''.join(parts+payload)

class SmsgGuardTests(unittest.TestCase):
    def setUp(self):
        temp=self.enterContext(TemporaryDirectory())
        self.root=Path(temp)
        self.formats=FormatRegistry()
        self.formats.register(smsg.SystemText())
        self.reg=GameAssetRegistry()
        self.reg.register_archive_codec(ArchiveCodec())
        self.raw=synthetic()
        self.outer=archive({'strSystem.smsg':self.raw,'unrelated.bin':b'keep'})
        self.profile=GameProfile('owned:system','1.0.0','Owned game','Owned engine','Edition',(
            GameSource('system.pac',CodecRef('fixture:archive','1.0.0'),
                       (GameAssetRule('strSystem.smsg','dialogue',CodecRef(CODEC,'1.0.0',CONFIG)),),
                       sha256(self.outer).hexdigest()),),source_locales=('en',))
        self.context=NativePackageContext('en','pl')
        self.w=workspace.create_workspace({'system.pac':BytesIO(self.outer)}, self.profile, self.root/'work',
                    self.reg,self.formats,context=self.context, import_kinds=['dialogue'],reserve_bytes=0)
        self.member=self.w.manifest['assets'][0]['document_path']
        self.doc=self.formats.parse(CODEC,self.raw,CONFIG)
        self.good=self.formats.render(self.doc,{'row-00000':'Edited %s#n#Icon[12]'},CONFIG)
        self.forged=self.good.replace(b'Native Chinese',b'Forged Chinese')
        self.assertEqual(self.formats.parse(CODEC,self.good,CONFIG).units,self.formats.parse(CODEC,self.forged,CONFIG).units)

    def assert_good_and_forged(self,root,label):
        exported=workspace.export_workspace(root,self.root/('good-'+label),self.reg,self.formats,reserve_bytes=0,
                        document_replacements={self.member:self.good})
        values=json.loads((exported.root/'system.pac').read_bytes())
        self.assertEqual(bytes.fromhex(values['strSystem.smsg']),self.good)
        self.assertEqual(bytes.fromhex(values['unrelated.bin']),b'keep')
        self.assertEqual(smsg.parse_table(self.good).values[:2],smsg.parse_table(self.raw).values[:2])
        with self.assertRaises(GameAssetError) as caught:
            workspace.export_workspace(root,self.root/('forged-'+label),self.reg,self.formats,reserve_bytes=0,
                            document_replacements={self.member:self.forged})
        self.assertEqual(caught.exception.code,'document_integrity')
        self.assertFalse((self.root/('forged-'+label)).exists())

    def package(self, document):
        from types import SimpleNamespace
        folder=self.root/('portable-'+sha256(document).hexdigest()[:12]);folder.mkdir()
        inventory={}
        manifest_sha=sha256(json_bytes(self.w.manifest)).hexdigest()
        metadata={'source_locale':'en','target_locale':'pl'}
        publication={'documents':{self.member:'native.smsg'},'images':{}}
        write_member(folder,'project/native.smsg',document,inventory,kind='project')
        source={'workspace':self.w.root,'publication':publication,'manifest_sha256':manifest_sha,'import_kinds':['dialogue']}
        fields=native_game_assets.capture(source,folder,inventory,{},PackageLimits(min_free_bytes=0),metadata=metadata)
        package=SimpleNamespace(metadata=metadata,files=inventory,native_game_assets=fields)
        path=folder/'portable.zip'
        with zipfile.ZipFile(path,'w') as stream:
            for name in inventory:stream.write(folder/name,name)
        imported=native_game_assets.remap(fields,{})
        capture=folder/'restored'
        capture.mkdir()
        with zipfile.ZipFile(path) as stream:
            root=native_game_assets.stage(package,stream,capture,imported,PackageLimits(min_free_bytes=0))
        return root/'workspace'

    def test_workspace_accepts_canonical_english_only_and_rejects_other_language_mutation(self):
        self.assert_good_and_forged(self.w.root,'direct')

    def test_portable_workspace_keeps_native_guard_after_restore(self):
        workspace.validate_workspace_manifest(self.w.manifest)
        restored=self.package(self.raw)
        self.assert_good_and_forged(restored,'portable')

    def test_portable_capture_rejects_nonmatching_immutable_source_bytes(self):
        with self.assertRaises(PackageError):
            self.package(self.forged)

    def test_lower_sdk_cannot_advertise_profile_without_host_guard(self):
        bundle.validate_profile_sdk((self.profile,), '2.25.1')
        with self.assertRaises(bundle.ProfileBundleError):
            bundle.validate_profile_sdk((self.profile,), '2.25.0')
        old_source=replace(self.profile.sources[0],rules=(
            GameAssetRule('strSystem.smsg','dialogue',CodecRef('fixture:unchanged','1.0.0')),))
        bundle.validate_profile_sdk((replace(self.profile,sources=(old_source,)),), '2.24.0')

    def test_runtime_controls_and_unselected_language_slots_fixed(self):
        a=smsg.parse_table(self.good)
        b=smsg.parse_table(self.raw)
        self.assertEqual(a.values[::3],b.values[::3])
        self.assertEqual(a.values[1::3],b.values[1::3])
        for bad in ('Changed #n#Icon[12]','Changed %s#n#Icon[2]','Changed %s#n#Icon[12]#unknown'):
            with self.subTest(bad=bad),self.assertRaises(smsg.FormatError):
                self.formats.render(self.doc,{'row-00000':bad},CONFIG)
        self.assertEqual(self.formats.render(self.doc,{},CONFIG),self.raw)

if __name__=='__main__':unittest.main()
