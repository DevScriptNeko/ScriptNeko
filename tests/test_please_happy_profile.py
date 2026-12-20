"""Published recipe discovery must close using only declared local providers."""
from pathlib import Path
import json,shutil
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.workspace import profile_capabilities,validate_profile_context
from scriptneko.sdk import NativePackageContext

ROOT=Path(__file__).resolve().parents[1]


def test_published_profile_catalogue_and_isolated_provider_closure(tmp_path):
    folder=plugin_path(ROOT / 'plugins', 'profile_please_be_happy')
    manifest=json.loads((folder/'plugin.json').read_text())
    validate_manifest(manifest)
    assert manifest['version']=='2.0.0'and manifest['enabled_by_default']is False
    profile,=read_profile_bundle(folder,manifest)
    files=[f.name for source in profile.sources for f in getattr(source,'files',(source,))]
    assert len(files)==len(set(files))==544
    assert len(profile.sources)==68
    catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
    assert catalog['version']==profile.version=='2.0.0'
    plugins=tmp_path/'plugins';plugins.mkdir()
    for name in('vn_unity_container','resource_loose_raster','profile_please_be_happy'):
        shutil.copytree(plugin_path(ROOT / 'plugins', name),plugins/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    manager=PluginManager(plugins,config_getter=lambda:{},data_root=tmp_path/'data')
    try:
        assert not manager.discovery_errors
        assets,formats=GameAssetRegistry(),FormatRegistry()
        for name in('vn_unity_container','resource_loose_raster'):
            context=manager.load(name)
            for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
            for codec in context.package_codecs.values():assets.register_package_codec(codec)
            for codec in context.image_codecs.values():assets.register_image_codec(codec)
            for codec in context.formats.values():formats.register(codec)
        loaded,=manager.load('profile_please_be_happy').game_profiles.values()
        assert profile_capabilities(loaded,assets,formats)=={'read':True,'write':True,'reason':None}
        validate_profile_context(loaded,assets,NativePackageContext('en','pl'))
    finally:
        assert manager.shutdown()==[]
