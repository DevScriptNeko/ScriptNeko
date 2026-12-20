# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from tests.profile_paths import plugin_path
from scriptneko.sdk import GameAssetError,NativePackageContext,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.somnium2_rgba_package import Somnium2RgbaPackage,VARIANT
from plugins.vn_unity_container.rgba_promotion_bundle import RgbaTextureBundle
from plugins.vn_unity_container.somnium2_rgba_image import Somnium2LosslessRgbaImage,VARIANT as IMAGE
from plugins.vn_unity_container.somnium2_assets import UNITY
from tests.test_somnium2_rgba_image import fixture
from tests.test_rewrite_unity_serialized import fixture as serialized
from tests.test_rewrite_unityfs import fixture as bundle

CTX=NativePackageContext('ja','en');CFG={'variant':VARIANT}


class OwnedScope(Somnium2RgbaPackage):
    def __init__(self):
        self.cancellation=None;self.groups=tuple({'kind':'bundle','name':n,'files':[n]} for n in('first.bundle','second.bundle'));self.readonly=(('owned.loader',sha256(b'owned loader').hexdigest()),);self.required=frozenset(('first.bundle','second.bundle','owned.loader'));self.children=(RgbaTextureBundle(),RgbaTextureBundle())


def sources():
    result={'owned.loader':BytesIO(b'owned loader')}
    for name,fmt in zip(('first.bundle','second.bundle'),(10,25),strict=True):
        cab,_,_=serialized([(1,28,fixture(fmt,tail=bytes(16)))],version=22,unity_version=UNITY);result[name]=BytesIO(bundle([('CAB-owned',cab)],format_version=7,engine=UNITY,metadata_method=3,block_method=3))
    return result


class ReviewedGraphicsScopeTests(TestCase):
    def test_complete_loader_scope_native_rebuild_and_mixed_batch_order(self):
        codec=OwnedScope();native=sources();index=codec.inspect(native,CFG,context=CTX);image=Somnium2LosslessRgbaImage();cfg={'variant':IMAGE,'unity_version':UNITY};member=index.members[1];raw=BytesIO();codec.read_member(native,index,member.key,raw,CFG,context=CTX);doc=image.decode(raw.getvalue(),cfg);frame=doc.frames[0];w,h,p=decode_png_rgba(frame.png);desired=bytes((17,81,139,197))+p[4:];updated=image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,desired)},cfg)
        outputs={n:BytesIO() for n in native}
        with patch.object(codec.children[0],'rebuild',side_effect=AssertionError('Unchanged child must use witnessed physical copy')) as unchanged,patch.object(codec.children[1],'rebuild',wraps=codec.children[1].rebuild) as changed:
            codec.rebuild(native,index,{member.key:BytesIO(updated)},outputs,CFG,context=CTX)
        unchanged.assert_not_called();self.assertEqual(changed.call_count,1)
        self.assertEqual(outputs['owned.loader'].getvalue(),b'owned loader');self.assertEqual(outputs['first.bundle'].getvalue(),native['first.bundle'].getvalue());fresh=codec.inspect(outputs,CFG,context=CTX);raw=BytesIO();codec.read_member(outputs,fresh,member.key,raw,CFG,context=CTX);self.assertEqual(decode_png_rgba(image.decode(raw.getvalue(),cfg).frames[0].png)[2],desired)
        visited=[]
        class Sink(BytesIO):
            def __init__(self,key):super().__init__();visited.append(key)
        keys=tuple(m.key for m in reversed(fresh.members));codec.read_members(outputs,fresh,keys,Sink,CFG,context=CTX);self.assertEqual(visited,list(keys))

    def test_missing_changed_loader_opaque_snapshot_and_aliases_fail_closed(self):
        codec=OwnedScope();native=sources();index=codec.inspect(native,CFG,context=CTX)
        for bad in ({k:v for k,v in native.items() if k!='owned.loader'},dict(native,**{'owned.loader':BytesIO(b'wrong loader')})):
            with self.assertRaises(GameAssetError):codec.inspect(bad,CFG,context=CTX)
        with self.assertRaises(GameAssetError):codec.rebuild(native,index,{},native,CFG,context=CTX)
        with self.assertRaises(GameAssetError):codec.checked(native,replace(index,state=replace(index.state,readonly=())),CFG,CTX)
        with self.assertRaises(GameAssetError):codec.checked(native,index,CFG,NativePackageContext('en','pl'))

    def test_real_scope_contains_all_549_groups_and_no_duplicated_native_files(self):
        codec=Somnium2RgbaPackage();self.assertEqual(len(codec.groups),549);self.assertEqual(len(codec.required),554);names=[n for g in codec.groups for n in g['files']];self.assertEqual(len(names),len(set(names)));self.assertEqual(len(names),552)

    def test_noop_bundle_and_physical_files_copy_exact_without_child_rebuild(self):
        from plugins.vn_unity_container.rgba_promotion_package import RgbaPhysicalPackage
        from tests.test_rgba_promotion_package import setup,CFG as PHYSICAL
        native=sources();physical,_=setup();native.update(physical);codec=OwnedScope();codec.groups+=({'kind':'physical','name':'owned.assets','files':['owned.assets','pixels.resS'],'config':PHYSICAL},);codec.children+=(RgbaPhysicalPackage(),);codec.required=frozenset(native)
        cab,_,_=serialized([(1,28,fixture(10,tail=bytes(16)))],version=22,unity_version=UNITY)
        native['first.bundle']=BytesIO(bundle([('CAB-owned',cab),('opaque',b'unknown bytes'*10000)],format_version=7,engine=UNITY,metadata_method=3,block_method=0,digest=b'Q'*16))
        index=codec.inspect(native,CFG,context=CTX);outputs={n:BytesIO() for n in native}
        from contextlib import ExitStack
        with ExitStack() as owned:
            for child in codec.children:owned.enter_context(patch.object(child,'rebuild',side_effect=AssertionError('No-op child rebuilt')))
            codec.rebuild(native,index,{},outputs,CFG,context=CTX)
        self.assertEqual({n:o.getvalue() for n,o in outputs.items()},{n:s.getvalue() for n,s in native.items()})

    def test_source_aba_during_witnessed_physical_copy_is_rejected(self):
        native=sources();cab,_,_=serialized([(1,28,fixture(10,tail=bytes(16)))],version=22,unity_version=UNITY)
        original=bundle([('CAB-owned',cab),('opaque',b'P'*196608)],format_version=7,engine=UNITY,metadata_method=3,block_method=0,chunk_size=65536)
        native['first.bundle']=BytesIO(original);codec=OwnedScope();index=codec.inspect(native,CFG,context=CTX)
        class MutatingSink(BytesIO):
            def __init__(self):super().__init__();self.calls=0
            def write(self,raw):
                self.calls+=1;stream=native['first.bundle'];position=stream.tell()
                if self.calls in(1,2):
                    stream.seek(70000);stream.write(bytes([original[70000]^1]) if self.calls==1 else original[70000:70001]);stream.seek(position)
                return super().write(raw)
        outputs={n:BytesIO() for n in native};outputs['first.bundle']=MutatingSink()
        with self.assertRaises(GameAssetError) as caught:codec.rebuild(native,index,{},outputs,CFG,context=CTX)
        self.assertEqual(caught.exception.code,'conflict');self.assertEqual(native['first.bundle'].getvalue(),original)

    def test_optional_recipes_keep_every_normal_text_binding_and_unique_native_files(self):
        import json
        from pathlib import Path
        from scriptneko.sdk import profile_from_dict
        from plugin_manifest import validate_manifest
        plugins = Path(__file__).resolve().parents[1] / 'plugins'
        normal_path = plugin_path(plugins, 'profile_somnium2_native_assets')
        normal = json.loads((normal_path / 'profiles.json').read_text(encoding='utf8'))['profiles']
        base = plugin_path(plugins, 'profile_somnium2_rgba_optin')
        optional = json.loads((base / 'profiles.json').read_text(encoding='utf8'))['profiles']
        manifest = json.loads((base / 'plugin.json').read_text(encoding='utf8'))
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default']);self.assertEqual(len(optional),4)
        codec=Somnium2RgbaPackage();graphics=set(n for g in codec.groups for n in g['files'])
        # Match the four language pairs by recipe, not by the position of
        # newer English HDR profiles that have no opt-in RGBA counterpart.
        original = {p['profile_id'].split(':', 1)[1]: p for p in normal if p['version'] == '1.0.0'}
        self.assertEqual(set(original), {'en-native-v1', 'ja-native-v1', 'zh-cn-native-v1', 'zh-tw-native-v1'})
        self.assertCountEqual([p['profile_id'].split(':', 1)[1] for p in optional], list(original))
        for after in optional:
            before = original[after['profile_id'].split(':', 1)[1]]
            profile_from_dict(after);self.assertEqual(before['source_locales'],after['source_locales'])
            text=[s for s in before['sources'] if not set(f['name'] for f in s.get('files',[s]))<=graphics]
            self.assertEqual(after['sources'][:-1],text)
            files=[f['name'] for s in after['sources'] for f in s.get('files',[s])];self.assertEqual(len(files),len(set(files)))
            group=after['sources'][-1];self.assertEqual({f['name'] for f in group['files']},codec.required);self.assertEqual(group['package']['codec_id'],codec.codec_id)
            self.assertEqual(len(group['rules']),1);self.assertEqual(group['rules'][0]['pattern'],'*.texture2d')
