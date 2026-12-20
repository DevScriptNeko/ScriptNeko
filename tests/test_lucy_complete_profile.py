"""Lucy 2.0.0 recipe: isolated resolution and immutable renderer context."""
from pathlib import Path
from io import BytesIO
from dataclasses import replace
from hashlib import sha256
import json
import os
import shutil
import pytest

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities, inspect_sources
from scriptneko.sdk import GameAssetError, NativePackageContext, profile_to_dict
from tests.test_rewrite_nknoevl import fixture
from tests.test_nknoevl_extra import xml

ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path(os.environ.get('SCRIPTNEKO_LUCY_COMPLETE_PROFILE_DIR',str(plugin_path(ROOT / 'plugins', 'profile_lucy_localization')))).resolve()


def test_isolated_profile_catalog_and_all_providers_resolve(tmp_path):
    folder = tmp_path/'plugins'
    folder.mkdir()
    for name in ('vn_nknoevl','vn_nknoevl_extra'):
        shutil.copytree(plugin_path(ROOT / 'plugins', name),folder/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(FOLDER,folder/'profile_lucy_localization')
    manager = PluginManager(folder,data_root=tmp_path/'data',config_getter=lambda:{})
    try:
        assert not manager.discovery_errors
        assets,formats = GameAssetRegistry(),FormatRegistry()
        for name in ('vn_nknoevl','vn_nknoevl_extra'):
            context = manager.load(name)
            for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
            for codec in context.image_codecs.values(): assets.register_image_codec(codec)
            for codec in context.formats.values(): formats.register(codec)
        context = manager.load('profile_lucy_localization')
        profile = context.game_profiles['profile_lucy_localization:windows-steam-430960-nkpack-en-v1']
        path = folder/'profile_lucy_localization'
        manifest = json.loads((path/'plugin.json').read_text(encoding='utf8'))
        validate_manifest(manifest)
        assert not manifest['enabled_by_default']
        assert profile.version == '2.0.0' and profile.source_locales == ('en',)
        assert len(profile.sources) == 6
        declared = read_profile_bundle(path, manifest)
        assert context.game_profiles == {item.profile_id: item for item in declared}
        assert json.loads((path/'profiles.json').read_text(encoding='utf8'))['profiles'] == [
            profile_to_dict(item) for item in declared]
        header = read_profile_catalog({'path':path,'manifest':manifest})[profile.profile_id]
        assert all(header[key] == getattr(profile,key) for key in HEADER_FIELDS)
        assert profile_capabilities(profile,assets,formats) == {'read':True,'write':True,'reason':None}
        for source in profile.sources:
            if source.name.endswith('.nkpack'):
                assert source.archive.codec_id == 'vn_nknoevl_extra:nkpack-spooled'
            if source.name in ('Engine.dll','d3dx9_40.dll'):
                assert len(source.rules) == 1 and source.rules[0].kind == 'passthrough'
            for rule in source.rules:
                if rule.kind == 'image' and rule.pattern.lower().endswith('.jpg'):
                    assert rule.codec.codec_id == 'vn_nknoevl_extra:directx-jpeg-png-lossless'
        # Owned valid native containers allow fingerprint tests to reach both
        # renderer dependencies without reading/executing any installed game.
        bodies = {s.name:(fixture([('owned.bin',b'Owned')]) if s.name.endswith('.nkpack') else
                           xml() if s.name.endswith('.xml') else b'Owned renderer context') for s in profile.sources}
        owned = replace(profile,sources=tuple(replace(s,sha256=sha256(bodies[s.name]).hexdigest()) for s in profile.sources))
        for name in ('Engine.dll','d3dx9_40.dll'):
            missing = {key:BytesIO(value) for key,value in bodies.items() if key != name}
            with pytest.raises(GameAssetError):
                inspect_sources(missing,owned,assets,context=NativePackageContext('en','pl'))
            changed = {key:BytesIO(value if key != name else value+b'changed') for key,value in bodies.items()}
            with pytest.raises(GameAssetError) as error:
                inspect_sources(changed,owned,assets,context=NativePackageContext('en','pl'))
            assert error.value.code == 'source_fingerprint'
    finally:
        manager.shutdown()
