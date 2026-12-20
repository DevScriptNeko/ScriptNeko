# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import json
import pytest
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from scriptneko.sdk import PluginContext, GamePackage, NativePackageContext, GameAssetError, profile_to_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities, validate_profile_context
from plugins.vn_unity_container.plugin import setup as unity_setup
from plugins.vn_coffee2_localization.plugin import setup as csv_setup
from plugins.vn_unity_container.coffee1_graphics_package import Coffee1GraphicsPackage

ROOT = Path(__file__).resolve().parents[1]


def test_complete_coffee1_recipe_exact_providers_disjoint_sources_and_polish_gate():
    directory = plugin_path(ROOT / 'plugins', 'profile_coffee_talk_localization')
    manifest = json.loads((directory / 'plugin.json').read_text(encoding='utf8'))
    validate_manifest(manifest)
    profiles = read_profile_bundle(directory, manifest)
    assert len(profiles) == 1
    profile = profiles[0]
    assert profile.version == manifest['version'] == '2.0.0'
    assert manifest['enabled_by_default'] is False
    assert (directory / 'LICENSE').read_bytes() == (ROOT / 'LICENSE').read_bytes()
    Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf8'))).validate(profile_to_dict(profile))
    assert len(profile.sources) == 14
    names = [f.name for s in profile.sources for f in (s.files if type(s) is GamePackage else (s,))]
    assert len(names) == len(set(names)) == 35
    csv, graphics, *flags = profile.sources
    assert len(csv.files) == 3
    assert csv.archive.config['enable_polish_when_ui_complete'] is True
    assert {f.name for f in graphics.files} == Coffee1GraphicsPackage().required
    assert len(flags) == 12
    assert all(s.name.endswith('.png') for s in flags)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for identity, setup in (('vn_unity_container', unity_setup), ('vn_coffee2_localization', csv_setup)):
        context = PluginContext(identity)
        setup(context)
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.package_codecs.values(): assets.register_package_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        for codec in context.formats.values(): formats.register(codec)
    assert profile_capabilities(profile, assets, formats) == {'read': True, 'write': True, 'reason': None}
    validate_profile_context(profile, assets, NativePackageContext('en', 'pl'))
    with pytest.raises(GameAssetError):
        validate_profile_context(profile, assets, NativePackageContext('en', 'ja'))
    catalog = read_profile_catalog({'path': directory, 'manifest': manifest})[profile.profile_id]
    assert (catalog['platform'], catalog['distribution']) == ('windows', 'steam')
