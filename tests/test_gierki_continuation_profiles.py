"""GPL-3.0-only. Combined inert profiles and owned bytes; no game resources."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_bgi import scenario
from plugins.vn_bgi.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS,read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,profile_capabilities
from scriptneko.game_patches.delta import encode,decode
from scriptneko.sdk import (PluginContext,GameAssetError,GameProfile,GameSource,GameAssetRule,
    CodecRef,NativePackageContext,profile_to_dict,decode_png_rgba,encode_rgba_png)
from tests.test_rewrite_bgi_cbg1 import own_archive,own_image
from tests.test_rewrite_bgi_dsc import fixture as dsc_fixture
from tests.test_rewrite_bgi_scenario import fixture as script_fixture

ROOT=Path(__file__).resolve().parents[1]
PACKAGES=("profile_making_lovers_localization","profile_fureraba_localization")
IMAGE_ARC={"variant":"arc20-cbg1-native-v1","name_encoding":"cp932"}
TEXT_ARC={"variant":"arc20-dsc1-native-v1","name_encoding":"cp932"}
IMAGE={"variant":"cbg1-gray8-bgr24-bgra32-v1"}
TEXT={"variant":"bgi1-literal0140-cp932-v1","envelope":"dsc1"}


def providers():
    context=PluginContext("vn_bgi");setup(context)
    assets,formats=GameAssetRegistry(),FormatRegistry()
    for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
    for codec in context.image_codecs.values():assets.register_image_codec(codec)
    for adapter in context.formats.values():formats.register(adapter)
    for adapter in context.package_codecs.values():assets.register_package_codec(adapter)
    return assets,formats


def fixture(edition):
    image,_=own_image(width=2+edition,height=2,channels=4,seed=edition+1)
    script,_=script_fixture(["Owned source edition "+str(edition)+".","Owned second."])
    native=dsc_fixture(script,len(script),len(script))
    originals={"images.arc":own_archive([("same-name",image),("opaque-image-peer",b"Owned opaque native bytes")]),
               "scenario.arc":own_archive([("same-name",native),("opaque-script-peer",b"Owned opaque script bytes")])}
    profile=GameProfile("owned:combined-"+str(edition),"1.0.0","Owned combined profile","BGI","Generated edition",(
        GameSource("images.arc",CodecRef("vn_bgi:arc20-cbg1","1.0.0",IMAGE_ARC),
            (GameAssetRule("same-name","image",CodecRef("vn_bgi:cbg1","1.0.0",IMAGE)),),sha256(originals["images.arc"]).hexdigest()),
        GameSource("scenario.arc",CodecRef("vn_bgi:arc20-dsc1","1.0.0",TEXT_ARC),
            (GameAssetRule("same-name","dialogue",CodecRef("vn_bgi:scenario1","1.0.0",TEXT)),),sha256(originals["scenario.arc"]).hexdigest())))
    return profile,originals,native


class SyntheticCombinedProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection",side_effect=AssertionError("No network")))
        self.enterContext(patch("requests.sessions.Session.request",side_effect=AssertionError("No providers")))
        self.assets,self.formats=providers()

    def test_two_native_sources_combined_host_edits_opaque_preservation_and_shared_delta(self):
        profile,originals,native=fixture(0)
        self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{"read":True,"write":True,"reason":None})
        with tempfile.TemporaryDirectory(prefix="sn-owned-bgi-combined-")as temporary:
            root=Path(temporary)
            imported=create_workspace({name:BytesIO(raw)for name,raw in originals.items()},profile,root/"workspace",
                self.assets,self.formats,context=NativePackageContext("en","pl"),reserve_bytes=0)
            self.assertEqual(sorted(asset["kind"]for asset in imported.manifest["assets"]),["dialogue","image"])
            self.assertEqual({asset["member_name"]for asset in imported.manifest["assets"]},{"same-name"})
            noop=export_workspace(imported.root,root/"noop",self.assets,self.formats,reserve_bytes=0)
            self.assertEqual({name:(noop.root/name).read_bytes()for name in originals},originals)
            text=next(asset for asset in imported.manifest["assets"]if asset["kind"]=="dialogue")
            image=next(asset for asset in imported.manifest["assets"]if asset["kind"]=="image")
            document=self.formats.parse("vn_bgi:scenario1",native,TEXT)
            changed_script=self.formats.render(document,{document.units[0].key:"Owned translated."},TEXT)
            width,height,rgba=decode_png_rgba((imported.root/image["frames"][0]["image_path"]).read_bytes())
            changed=bytearray(rgba);changed[0]^=1
            output=export_workspace(imported.root,root/"edited",self.assets,self.formats,
                document_replacements={text["document_path"]:changed_script},
                image_replacements={image["frames"][0]["image_path"]:encode_rgba_png(width,height,bytes(changed))},reserve_bytes=0)
            for source in profile.sources:
                original=originals[source.name];built=(output.root/source.name).read_bytes()
                archive=self.assets.get_archive_codec(source.archive.codec_id,"1.0.0")
                old=archive.inspect(BytesIO(original),source.archive.config)
                new=archive.inspect(BytesIO(built),source.archive.config)
                start=old.state.data_offset
                self.assertEqual(built[start:len(original)],original[start:])
                self.assertEqual(old.members[1].state,new.members[1].state)
                extracted=BytesIO();archive.read_member(BytesIO(built),new,new.members[0].key,extracted,source.archive.config)
                if source.name=="scenario.arc":
                    self.assertEqual(extracted.getvalue(),changed_script)
                    parsed=self.formats.parse("vn_bgi:scenario1",extracted.getvalue(),TEXT)
                    self.assertEqual(parsed.units[0].source,"Owned translated.")
                    self.assertEqual([unit.speaker for unit in parsed.units],[unit.speaker for unit in document.units])
                else:
                    decoded=self.assets.get_image_codec("vn_bgi:cbg1","1.0.0").decode(extracted.getvalue(),IMAGE)
                    self.assertEqual(decode_png_rgba(decoded.frames[0].png)[2],bytes(changed))
                delta,applied=BytesIO(),BytesIO()
                encode(BytesIO(original),BytesIO(built),delta,original_size=len(original),output_size=len(built))
                decode(BytesIO(original),BytesIO(delta.getvalue()),applied,original_size=len(original),output_size=len(built))
                self.assertEqual(applied.getvalue(),built)

    def test_foreign_edition_with_identical_source_names_is_rejected_by_complete_hash(self):
        profile,originals,_=fixture(0)
        _foreign,other,_=fixture(1)
        with tempfile.TemporaryDirectory(prefix="sn-owned-bgi-foreign-")as temporary:
            for number,name in enumerate(originals):
                supplied={key:BytesIO(other[key]if key==name else raw)for key,raw in originals.items()}
                with self.subTest(source=name),self.assertRaises(GameAssetError):
                    create_workspace(supplied,profile,Path(temporary)/str(number),self.assets,self.formats,
                        context=NativePackageContext("en","pl"),reserve_bytes=0)


class CurrentCombinedProfilePackages(unittest.TestCase):
    def test_current_packages_inert_gpl_catalog_schema_and_source_role_contracts(self):
        assets,formats=providers()
        schema=Draft202012Validator(json.loads((ROOT/"schemas/game-profile-v1.schema.json").read_text("utf-8")))
        identities=set()
        for package in PACKAGES:
            with self.subTest(package=package):
                folder=plugin_path(ROOT / "plugins", package)
                self.assertEqual({path.name for path in folder.iterdir()},
                    {"plugin.json","profiles.json","profile-catalog.json","README.md","LICENSE"})
                manifest=json.loads((folder/"plugin.json").read_text("utf-8"));validate_manifest(manifest)
                self.assertEqual(manifest["capabilities"],["game_profiles"])
                self.assertIs(manifest["enabled_by_default"],False)
                self.assertEqual((manifest["api_version"],manifest["min_sdk"]),(2,"2.25.0" if package=="profile_making_lovers_localization" else "2.20.0"))
                self.assertNotIn("entrypoint",manifest);self.assertNotIn("dependencies",manifest)
                self.assertEqual((folder/"LICENSE").read_bytes(),(ROOT/"LICENSE").read_bytes())
                profiles={p.profile_id: p for p in read_profile_bundle(folder,manifest)}
                self.assertEqual(set(profiles),set(manifest['game_profiles']))
                app, original, current = (('1200720','1.4.0','1.9.0') if package=="profile_making_lovers_localization"
                                          else ('822760','1.3.0','1.6.0'))
                profile=profiles[f'{package}:windows-steam-{app}-cbg1-and-literals-v1']
                self.assertEqual((manifest['version'],profile.version),(current,original))
                self.assertNotIn(profile.profile_id,identities);identities.add(profile.profile_id)
                schema.validate(profile_to_dict(profile))
                header=read_profile_catalog({"path":folder,"manifest":manifest})[profile.profile_id]
                self.assertEqual({key:header[key]for key in HEADER_FIELDS},{key:getattr(profile,key)for key in HEADER_FIELDS})
                self.assertEqual((header["platform"],header["distribution"]),("windows","steam"));self.assertIsNone(profile.vndb_id)
                self.assertEqual([source.name for source in profile.sources],sorted(source.name for source in profile.sources))
                self.assertEqual(profile_capabilities(profile,assets,formats),{"read":True,"write":True,"reason":None})
                self.assertEqual({rule.kind for source in profile.sources for rule in source.rules},{"image","dialogue"})
                for source in profile.sources:
                    if source.archive.codec_id == "vn_bgi:making-cbg-reviewed-loader-package":
                        from plugins.vn_bgi.cbg_promotion_package import ARCHIVES,LOADER,LOADER_SHA,VARIANT
                        self.assertEqual(package,"profile_making_lovers_localization")
                        self.assertEqual({f.name for f in source.files},{*ARCHIVES,LOADER})
                        self.assertEqual(next(f.sha256 for f in source.files if f.name==LOADER),LOADER_SHA)
                        self.assertEqual(dict(source.archive.config),{'variant':VARIANT})
                        self.assertEqual(len(source.rules),228)
                        for rule in source.rules:
                            self.assertEqual((rule.kind,rule.codec.codec_id,rule.codec.version),('image','vn_bgi:cbg2-exact-promote-cbg1','1.0.0'))
                            self.assertEqual(dict(rule.codec.config),{'variant':'making-lovers-cbg2-unitquant-promote-cbg1-v1'})
                            self.assertNotIn('*',rule.pattern)
                        continue
                    self.assertRegex(source.sha256,"^[a-f0-9]{64}$")
                    self.assertEqual(source.archive.version,"1.0.0")
                    self.assertLessEqual(len(source.rules)+sum(len(rule.excludes)for rule in source.rules),256)
                    kinds={rule.kind for rule in source.rules};self.assertEqual(len(kinds),1)
                    kind=next(iter(kinds))
                    self.assertEqual(source.archive.codec_id,"vn_bgi:arc20-cbg1"if kind=="image"else"vn_bgi:arc20-dsc1")
                    self.assertEqual(dict(source.archive.config),IMAGE_ARC if kind=="image"else TEXT_ARC)
                    for rule in source.rules:
                        self.assertEqual((rule.codec.codec_id,rule.codec.version),("vn_bgi:cbg1"if kind=="image"else"vn_bgi:scenario1-literal-runs","1.0.0"))
                        config = dict(rule.codec.config)
                        if kind == "image" and config["variant"] == "cbg1-tall-gray8-bgr24-bgra32-v1":
                            permitted_tall = {
                                "profile_making_lovers_localization": ("Archive/data02850.arc", {"roll_main"}),
                                "profile_fureraba_localization": ("Archive/data02910.arc", {
                                    "fl_roll_hi", "fl_roll_mi", "fl_roll_ri", "fl_roll_yu"}),
                            }
                            archive, names = permitted_tall[package]
                            self.assertEqual(source.name, archive)
                            self.assertIn(rule.pattern, names)
                        elif kind == "dialogue" and config["variant"] == "bgi1-literal0140-cp932-opaque-separated-v1":
                            self.assertEqual(package, "profile_making_lovers_localization")
                            self.assertEqual(source.name, "Archive/data01499.arc")
                            self.assertEqual(config["envelope"], "dsc1")
                            self.assertNotIn("*", rule.pattern)
                        else:
                            self.assertEqual(config, IMAGE if kind == "image" else dict(TEXT,variant="bgi1-literal0140-cp932-separated-v1"))
                        if kind=="dialogue":self.assertNotEqual(rule.pattern,"*")

    def test_isolated_manager_registers_both_inert_profiles_without_user_state(self):
        with tempfile.TemporaryDirectory(prefix="sn-owned-bgi-registration-")as temporary:
            root=Path(temporary);collection=root/"plugins";collection.mkdir()
            for identity in ("vn_bgi",*PACKAGES):
                shutil.copytree(plugin_path(ROOT / "plugins", identity),collection/identity,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
            manager=PluginManager(collection,config_getter=lambda:{},data_root=root/"isolated-data")
            try:
                self.assertFalse(manager.discovery_errors)
                self.assertEqual(set(manager.records),{"vn_bgi",*PACKAGES})
                engine=manager.load("vn_bgi")
                self.assertIn("vn_bgi:scenario1",engine.formats);self.assertIn("vn_bgi:cbg1",engine.image_codecs)
                for identity in PACKAGES:
                    declared=manager.records[identity]['manifest']['game_profiles']
                    self.assertTrue(declared)
                    self.assertEqual(set(manager.load(identity).game_profiles),set(declared))
            finally:self.assertEqual(manager.shutdown(),[])
