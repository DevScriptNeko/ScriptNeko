"""Public native profile schema and disjoint literal rule bindings."""

from pathlib import Path
import json
import shutil

from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import _binding
from scriptneko.sdk import ArchiveMember
from plugin_manager import PluginManager
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import profile_capabilities


BASE_PROFILE = "profile_christmas_tina_native:steam-en-native-v1"
AUTHORED_PROFILE = "profile_christmas_tina_native:steam-en-authored-names-v1"


def test_exact_native_profile_and_disjoint_image_families():
    folder = (
        plugin_path(Path(__file__).resolve().parents[1] / "plugins", "profile_christmas_tina_native")
    )
    manifest = json.loads((folder / "plugin.json").read_text(encoding="utf8"))
    validate_manifest(manifest)
    profiles = {profile.profile_id: profile for profile in read_profile_bundle(folder, manifest)}
    profile = profiles[BASE_PROFILE]
    assert profile.version == "1.1.0" and len(profile.sources) == 9
    assert sum(len(getattr(s, "files", (s,))) for s in profile.sources) == 15
    assert (
        profile.sources[-1].rules[0].codec.codec_id
        == "vn_unity_container:tina-complete-adv-book"
    )
    for source in profile.sources[:-1]:
        for family in ("raw", "bc1", "bc3"):
            member = ArchiveMember("owned", f"owned.{family}.texture2d", 128)
            assert (
                _binding(member, source.rules).codec.codec_id
                == "vn_unity_container:tina-lossless-rgba32"
            )


def test_isolated_current_provider_profile_and_catalog(tmp_path):
    root = Path(__file__).resolve().parents[1]
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    for name in ("vn_unity_container", "profile_christmas_tina_native"):
        shutil.copytree(
            plugin_path(root / "plugins", name),
            plugins / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    manager = PluginManager(
        plugins, data_root=tmp_path / "data", config_getter=lambda: {}
    )
    try:
        assert not manager.discovery_errors
        provider = manager.load("vn_unity_container")
        bundle = manager.load("profile_christmas_tina_native")
        profiles = {profile.profile_id: profile for profile in bundle.game_profiles.values()}
        assert profiles[BASE_PROFILE].version == "1.1.0"
        assert profiles[AUTHORED_PROFILE].version == "1.2.0"
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for field, register in (
            ("formats", formats.register),
            ("archive_codecs", assets.register_archive_codec),
            ("package_codecs", assets.register_package_codec),
            ("image_codecs", assets.register_image_codec),
        ):
            for codec in getattr(provider, field).values():
                register(codec)
        for profile in (profiles[BASE_PROFILE], profiles[AUTHORED_PROFILE]):
            assert profile_capabilities(profile, assets, formats) == dict(
                read=True, write=True, reason=None
            )
        assert "vn_unity_container:tina-complete-adv-book" in provider.formats
        assert "vn_unity_container:tina-english-context" in provider.formats
        assert {
            "vn_unity_container:tina-native-physical",
            "vn_unity_container:tina-rgba-physical",
        } <= set(provider.package_codecs)
        assert {
            "vn_unity_container:tina-native-raster-bundle",
            "vn_unity_container:tina-rgba-raster-bundle",
        } <= set(provider.archive_codecs)
        assert {
            "vn_unity_container:tina-native-raw",
            "vn_unity_container:tina-native-bc1",
            "vn_unity_container:tina-native-bc3",
            "vn_unity_container:tina-lossless-rgba32",
        } <= set(provider.image_codecs)
    finally:
        manager.shutdown()
