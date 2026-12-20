# SPDX-License-Identifier: GPL-3.0-only
"""Public recipe must resolve through the registered API, without source overlap."""
from pathlib import Path
import json

from tests.profile_paths import plugin_path
from scriptneko.sdk import PluginContext, profile_from_dict
from plugins.vn_unity_container.plugin import setup


ROOT = Path(__file__).resolve().parents[1]


def test_complete_recipe_registered_graphics_and_disjoint_native_sources():
    directory = plugin_path(ROOT / 'plugins', 'profile_coffee_talk2_localization')
    manifest = json.loads((directory / 'plugin.json').read_text(encoding='utf8'))
    data = json.loads((directory / 'profiles.json').read_text(encoding='utf8'))
    recipe = data['profiles'][0]
    profile_from_dict(recipe)
    assert manifest['version'] == recipe['version'] == '1.0.0'
    assert manifest['enabled_by_default'] is False
    assert manifest['game_profiles'] == [recipe['profile_id']]
    assert recipe['source_locales'] == ['en']
    assert len(recipe['sources']) == 2
    text, graphics = recipe['sources']
    assert text['package']['codec_id'] == 'vn_coffee2_localization:polish-csv-group'
    assert len(text['files']) == 26
    assert len(graphics['files']) == 39
    files = [f['name'] for source in recipe['sources'] for f in source['files']]
    assert len(files) == len(set(files)) == 65
    context = PluginContext('vn_unity_container')
    setup(context)
    package = graphics['package']
    codec = context.package_codecs[package['codec_id']]
    assert codec.version == package['version']
    image = graphics['rules'][0]['codec']
    assert context.image_codecs[image['codec_id']].version == image['version']
    assert graphics['rules'][0]['pattern'] == '*.texture2d'
    assert set(f['name'] for f in graphics['files']) == codec.required
    assert codec.expected_images == 831
