"""SDK 2.26 single-file GamePackage admission, workspace and HTTP wizard."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator

from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import ProfileBundleError, read_profile_bundle, validate_profile_sdk
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, load_workspace
from scriptneko.sdk import (
    SDK_VERSION, ArchiveIndex, CodecRef, GameAssetError, GameAssetRule, GamePackage,
    GameProfile, NativeFile, NativePackageContext, profile_from_dict, profile_to_dict,
)
import test_game_asset_imports as intake
import test_game_asset_exports as delivery
import test_plugin_app as fixture
from test_game_asset_workspace import ArchiveCodec, ImageCodec, TextCodec, archive, png

PRIMARY='story.int'
KEY='script.cst'
ORIGINAL_DIALOGUE=b'[{"speaker":"Fixture","text":"hello","opaque":77}]'
RAW=archive({KEY:ORIGINAL_DIALOGUE,'opaque.bin':b'opaque bytes','hero.hg3':png('red')})
SPEC=CodecRef('fixture:single-context','1.0.0')
TEXT=CodecRef('fixture:text','1.0.0')
PAIR=NativePackageContext('en','pl')


class SingleSourceContextCodec:
    api_version=2
    codec_id=SPEC.codec_id
    version=SPEC.version
    can_write=True

    def __init__(self):
        self.archive=ArchiveCodec()

    def validate_context(self,config,*,context):
        if context!=PAIR:
            raise GameAssetError('unsupported_locale','Generated fixture requires English to Polish')

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        if set(sources)!={PRIMARY}:
            raise GameAssetError('sources','Expected one declared fixture file')
        indexed=self.archive.inspect(sources[PRIMARY],config)
        return ArchiveIndex(self.codec_id,indexed.members,context)

    def read_member(self,sources,index,member_key,output,config,*,context):
        if index.state!=context:
            raise GameAssetError('conflict','The native locale pair changed')
        self.archive.read_member(sources[PRIMARY],index,member_key,output,config)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        if index.state!=context:
            raise GameAssetError('conflict','The native locale pair changed')
        assert set(outputs)=={PRIMARY}
        self.archive.rebuild(sources[PRIMARY],index,replacements,outputs[PRIMARY],config)


def game():
    return GameProfile('fixture:single-context-game','1.0.0','Fixture game','Fixture engine','Fixture edition',(
        GamePackage(PRIMARY,SPEC,(NativeFile(PRIMARY,sha256(RAW).hexdigest()),),
                    (GameAssetRule(KEY,'dialogue',TEXT),GameAssetRule('*.hg3','image',CodecRef('fixture:image','1.0.0')),GameAssetRule('*','passthrough'))),),
        source_locales=('en',))


def test_profile_schema_and_sdk_floor():
    assert SDK_VERSION=='2.27.0'
    profile=game()
    raw=profile_to_dict(profile)
    schema_path=Path(__file__).resolve().parents[1]/'schemas/game-profile-v1.schema.json'
    validator=Draft202012Validator(json.loads(schema_path.read_bytes()))
    assert validator.is_valid(raw)
    assert profile_from_dict(raw)==profile
    bad=profile_to_dict(profile)
    bad['sources'][0]['files']=[]
    assert not validator.is_valid(bad)
    with pytest.raises(GameAssetError):
        profile_from_dict(bad)
    with pytest.raises(GameAssetError):
        replace(profile.sources[0],files=(NativeFile('not-primary.int'),))
    validate_profile_sdk((profile,),'2.26.0')
    with pytest.raises(ProfileBundleError) as raised:
        validate_profile_sdk((profile,),'2.25.1')
    assert raised.value.code=='profile_bundle_sdk'
    with TemporaryDirectory() as temporary:
        root=Path(temporary).resolve()
        filename='profiles.json'
        root.joinpath(filename).write_text(json.dumps({'schema_version':1,'profiles':[raw]}),encoding='utf8')
        manifest={'id':'fixture','game_profiles':[profile.profile_id],'game_profiles_file':filename}
        assert read_profile_bundle(root,manifest|{'min_sdk':'2.26.0'})==(profile,)
        with pytest.raises(ProfileBundleError):
            read_profile_bundle(root,manifest|{'min_sdk':'2.25.1'})


def test_workspace_and_stream_alias_budgets(tmp_path):
    assets,formats=GameAssetRegistry(),FormatRegistry()
    assets.register_package_codec(SingleSourceContextCodec())
    formats.register(TextCodec())
    assets.register_image_codec(ImageCodec())
    source={PRIMARY:BytesIO(RAW)}
    with pytest.raises(GameAssetError):
        assets.inspect_package(SPEC.codec_id,{},context=PAIR)
    index=assets.inspect_package(SPEC.codec_id,source,context=PAIR)
    with pytest.raises(GameAssetError):
        assets.read_package_member(SPEC.codec_id,source,index,'0',source[PRIMARY],context=PAIR)
    with pytest.raises(GameAssetError):
        assets.rebuild_package(SPEC.codec_id,source,index,{},source,context=PAIR)
    with pytest.raises(GameAssetError):
        assets.rebuild_package(SPEC.codec_id,source,index,{}, {},context=PAIR)
    with pytest.raises(GameAssetError):
        inspect_sources(source,game(),assets,context=NativePackageContext('en','es'))
    inspection=inspect_sources(source,game(),assets,context=PAIR).public()
    assert inspection['dialogue']==1 and inspection['passthrough']==1
    workspace=create_workspace(source,game(),tmp_path/'work',assets,formats,context=PAIR,reserve_bytes=0)
    assert load_workspace(workspace.root).manifest==workspace.manifest
    exported=export_workspace(workspace.root,tmp_path/'noop',assets,formats,reserve_bytes=0)
    assert exported.root.joinpath(PRIMARY).read_bytes()==RAW
    asset,=tuple(x for x in workspace.manifest['assets'] if x['kind']=='dialogue')
    edited=formats.render(formats.parse(TEXT.codec_id,ORIGINAL_DIALOGUE,{}),{'0':'cześć'},{})
    output=export_workspace(workspace.root,tmp_path/'edited',assets,formats,reserve_bytes=0,
                            document_replacements={asset['document_path']:edited})
    native=json.loads(output.root.joinpath(PRIMARY).read_bytes())
    assert bytes.fromhex(native[KEY])==edited and bytes.fromhex(native['opaque.bin'])==b'opaque bytes'
    assert source[PRIMARY].getvalue()==RAW


class NativeSingleFileWizardTests(fixture.AppTestCase):
    setUp=intake.NativeImportTests.setUp
    post=intake.NativeImportTests.post
    ready=intake.NativeImportTests.ready
    imported=delivery.NativeExportTests.imported
    wait_export=delivery.NativeExportTests.wait_export
    export=delivery.NativeExportTests.export
    translated_and_approved=delivery.NativeExportTests.translated_and_approved

    def test_single_file_recipe_uses_normal_http_admission_and_delivery(self):
        self.runtime.game_assets.register_package_codec(SingleSourceContextCodec())
        self.profile=game()
        self.runtime.game_assets.register_game_profile(self.profile)
        self.inputs={PRIMARY:RAW}
        self.values['profile_id']=self.profile.profile_id
        described=[{'name':PRIMARY,'size':len(RAW)}]
        with patch('scriptneko.adapters.native_game_uploads.shutil.disk_usage',side_effect=AssertionError('Disk admission')):
            denied=self.client.post('/api/v1/game-assets/imports',json=self.values|{
                'files':described,'target_locale':'de'})
        self.assertEqual((denied.status_code,denied.json['code']),(400,'unsupported_locale'))
        self.translated_and_approved()
        identity,receipt=self.export()
        self.assertEqual([x['name'] for x in receipt['outputs']],[PRIMARY])
        path,_=self.runtime.game_asset_exports.file(1,self.project_id,identity,PRIMARY)
        native=json.loads(path.read_bytes())
        translated=json.loads(bytes.fromhex(native[KEY]))[0]
        self.assertEqual((translated['speaker'],translated['text'],translated['opaque']),('Fixture','Cześć',77))
        self.assertEqual(bytes.fromhex(native['opaque.bin']), b'opaque bytes')
        self.assertEqual(bytes.fromhex(native['hero.hg3']), png('blue'))
