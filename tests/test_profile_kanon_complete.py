# SPDX-License-Identifier: GPL-3.0-only
"""Current Kanon recipe/provider integration without original game resources."""

from pathlib import Path
import json
import shutil

from jsonschema import Draft202012Validator

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.formats import FormatRegistry
from scriptneko.sdk import GamePackage, profile_to_dict

ROOT = Path(__file__).resolve().parents[1]


def test_current_recipe_has_native_text_complete_images_and_frozen_font_routes():
    folder = plugin_path(ROOT / "plugins", "profile_kanon")
    manifest = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    validate_manifest(manifest)
    (profile,) = read_profile_bundle(folder, manifest)
    assert manifest["version"] == profile.version == "1.2.0"
    assert profile.vndb_id == "v33" and profile.source_locales == ("en",)
    value = json.loads((folder / "profiles.json").read_text(encoding="utf-8"))["profiles"][0]
    assert profile_to_dict(profile) == value
    Draft202012Validator(
        json.loads((ROOT / "schemas/game-profile-v1.schema.json").read_text(encoding="utf-8"))
    ).validate(value)
    physical = [
        f.name
        for source in profile.sources
        for f in (source.files if type(source) is GamePackage else (source,))
    ]
    assert len(physical) == len(set(physical)) == 22
    script = profile.sources[0]
    assert (
        type(script) is GamePackage and script.archive.codec_id == "vn_luca:voice-story"
    )
    cg = next(s for s in profile.sources if s.name == "files/image/EVENTCG.PAK")
    assert cg.archive.codec_id == "vn_luca:kanon-cg-immutable-aux"
    fonts = [s for s in profile.sources if "/FONT" in s.name]
    assert len(fonts) == 11 and all(
        s.archive.codec_id == "vn_luca:kanon-font-pak" for s in fonts
    )
    assert all(s.rules[0].codec.codec_id == "vn_luca:kanon-cz2-font" for s in fonts)
    catalog = read_profile_catalog({"path": folder, "manifest": manifest})[
        profile.profile_id
    ]
    assert (catalog["platform"], catalog["distribution"], catalog["version"]) == (
        "windows",
        "steam",
        "1.2.0",
    )


def test_isolated_luca_provider_resolves_every_current_recipe_reference(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    for name in ("vn_luca", "profile_kanon"):
        shutil.copytree(
            plugin_path(ROOT / "plugins", name),
            plugins / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    manager = PluginManager(
        plugins, data_root=tmp_path / "data", config_getter=lambda: {}
    )
    try:
        assert not manager.discovery_errors
        engine = manager.load("vn_luca")
        data = manager.load("profile_kanon")
        assets = GameAssetRegistry()
        formats = FormatRegistry()
        for field, register in (
            ("archive_codecs", assets.register_archive_codec),
            ("package_codecs", assets.register_package_codec),
            ("image_codecs", assets.register_image_codec),
            ("formats", formats.register),
        ):
            for codec in getattr(engine, field).values():
                register(codec)
        (profile,) = data.game_profiles.values()
        assert profile_capabilities(profile, assets, formats) == {
            "read": True,
            "write": True,
            "reason": None,
        }
        assert "vn_luca:kanon-font-pak" in engine.archive_codecs
        assert "vn_luca:kanon-cz2-font" in engine.image_codecs
    finally:
        assert manager.shutdown() == []
