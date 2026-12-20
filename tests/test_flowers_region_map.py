"""Owned region maps: exact native IDs, immutable source and palette refusal."""
from dataclasses import replace
import pytest

from tests.profile_paths import plugin_path
from plugins.vn_flowers_msk.codec import FlowersSearchRegionMap, CONFIG, LENGTH, PALETTE
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


@pytest.fixture(scope='module')
def native():
    raw = bytes(range(12)) * (LENGTH // 12)
    return raw, FlowersSearchRegionMap().decode(raw, CONFIG)


def test_every_native_region_and_replacement_remains_exact(native):
    raw, document = native
    codec = FlowersSearchRegionMap()
    assert codec.encode(document, {}, CONFIG) == raw
    width, height, rgba = decode_png_rgba(document.frames[0].png)
    assert (width, height) == (1280, 720)
    assert rgba[:48] == b''.join(bytes(color) for color in PALETTE)
    changed = bytearray(rgba)
    for index in range(12):
        changed[index*4:index*4+4] = bytes(PALETTE[(index+1) % 12])
    encoded = codec.encode(document, {'region-map': encode_rgba_png(width, height, bytes(changed))}, CONFIG)
    assert encoded == bytes((i+1) % 12 for i in range(12)) + raw[12:]
    assert codec.decode(encoded, CONFIG).frames[0].png == encode_rgba_png(width, height, bytes(changed))


def test_native_variants_and_document_rebinding_are_refused(native):
    raw, document = native
    codec = FlowersSearchRegionMap()
    for candidate in (raw[:-1], raw+b'\0', bytes([12])+raw[1:]):
        with pytest.raises(GameAssetError):
            codec.decode(candidate, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(replace(document, state='changed source witness'), {}, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(replace(document, frames=(replace(document.frames[0], frame_id='wrong'),)), {}, CONFIG)


def test_nonpalette_alpha_geometry_and_unknown_frames_are_refused(native):
    _, document = native
    codec = FlowersSearchRegionMap()
    width, height, rgba = decode_png_rgba(document.frames[0].png)
    for pixel in (bytes((1, 2, 3, 255)), bytes((0, 0, 0, 0))):
        target = encode_rgba_png(width, height, pixel+rgba[4:])
        with pytest.raises(GameAssetError):
            codec.encode(document, {'region-map': target}, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(document, {'region-map': encode_rgba_png(1, 1, bytes((0, 0, 0, 255)))}, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(document, {'unknown': document.frames[0].png}, CONFIG)


def test_published_winter_recipe_resolves_in_isolated_plugin_manager(tmp_path):
    from pathlib import Path
    from io import BytesIO
    import json
    import shutil
    from plugin_manager import PluginManager
    from plugin_manifest import validate_manifest
    from scriptneko.formats import FormatRegistry
    from scriptneko.game_assets import GameAssetRegistry
    from scriptneko.game_assets.catalog import read_profile_catalog, HEADER_FIELDS
    from scriptneko.game_assets.profile_bundle import read_profile_bundle
    from scriptneko.game_assets.workspace import profile_capabilities, inspect_sources
    from scriptneko.sdk import NativePackageContext, profile_to_dict
    root = Path(__file__).resolve().parents[1]
    folder = tmp_path/'plugins'
    folder.mkdir()
    for name in ('vn_innocent_grey', 'vn_flowers_msk', 'profile_flowers_hiver_localization'):
        shutil.copytree(plugin_path(root / 'plugins', name), folder/name,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    manager = PluginManager(folder, data_root=tmp_path/'data', config_getter=lambda: {})
    try:
        assert not manager.discovery_errors
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for name in ('vn_innocent_grey', 'vn_flowers_msk'):
            context = manager.load(name)
            for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
            for codec in context.image_codecs.values(): assets.register_image_codec(codec)
            for codec in context.formats.values(): formats.register(codec)
        context = manager.load('profile_flowers_hiver_localization')
        profile, = context.game_profiles.values()
        path = folder/'profile_flowers_hiver_localization'
        manifest = json.loads((path/'plugin.json').read_text(encoding='utf8'))
        validate_manifest(manifest)
        assert not manifest['enabled_by_default']
        assert len(profile.sources) == 4
        assert profile.version == '1.1.0' and profile.source_locales == ('en',)
        assert profile_capabilities(profile, assets, formats) == {'read': True, 'write': True, 'reason': None}
        assert json.loads((path/'profiles.json').read_text(encoding='utf8'))['profiles'] == [profile_to_dict(profile)]
        header = read_profile_catalog({'path':path, 'manifest':manifest})[profile.profile_id]
        assert all(header[key] == getattr(profile, key) for key in HEADER_FIELDS)
        system, = (source for source in profile.sources if source.name == 'system.iga')
        region, = (rule for rule in system.rules if rule.codec.codec_id == 'vn_flowers_msk:region-map')
        assert region.pattern == 'search01mask.msk' and region.kind == 'image'
        with pytest.raises(GameAssetError) as error:
            inspect_sources({source.name:BytesIO(b'owned foreign source') for source in profile.sources},
                            profile, assets, context=NativePackageContext('en', 'ja'))
        assert error.value.code == 'source_fingerprint'
    finally:
        manager.shutdown()
