# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import json
import pytest
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from scriptneko.sdk import PluginContext, NativePackageContext, GameAssetError, profile_to_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities, validate_profile_context
from plugins.vn_unity_container.plugin import setup
from plugins.vn_unity_container.opus_native_package import OpusNativePackage

ROOT = Path(__file__).resolve().parents[1]


def test_complete_native_recipe_schema_catalog_and_registered_provider_closure():
    directory = plugin_path(ROOT / 'plugins', 'profile_opus_starsong_graphics')
    manifest = json.loads((directory / 'plugin.json').read_text(encoding='utf8'))
    validate_manifest(manifest)
    profiles = read_profile_bundle(directory, manifest)
    assert len(profiles) == 1
    profile = profiles[0]
    assert manifest['version'] == profile.version == '2.0.0'
    assert manifest['enabled_by_default'] is False
    assert (directory / 'LICENSE').read_bytes() == (ROOT / 'LICENSE').read_bytes()
    Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf8'))).validate(profile_to_dict(profile))
    assert len(profile.sources) == 1
    source = profile.sources[0]
    assert len(source.files) == len({f.name for f in source.files}) == 264
    assert {f.name for f in source.files} == OpusNativePackage().required
    assert sum(r.kind == 'image' for r in source.rules) == 1
    assert sum(r.kind == 'dialogue' for r in source.rules) == 10
    context = PluginContext('vn_unity_container')
    setup(context)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
    for codec in context.package_codecs.values(): assets.register_package_codec(codec)
    for codec in context.image_codecs.values(): assets.register_image_codec(codec)
    for codec in context.formats.values(): formats.register(codec)
    assert profile_capabilities(profile, assets, formats) == {'read': True, 'write': True, 'reason': None}
    validate_profile_context(profile, assets, NativePackageContext('en', 'pl'))
    with pytest.raises(GameAssetError):
        validate_profile_context(profile, assets, NativePackageContext('ja', 'pl'))
    catalog = read_profile_catalog({'path': directory, 'manifest': manifest})[profile.profile_id]
    assert (catalog['platform'], catalog['distribution']) == ('windows', 'unknown')
