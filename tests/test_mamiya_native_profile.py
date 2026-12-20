"""Isolated public discovery and source-language admission; no installed assets."""

from pathlib import Path
import shutil

import pytest

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import profile_capabilities, _binding
from scriptneko.game_assets.locale_admission import validate_source_locale
from scriptneko.sdk import ArchiveMember, GameAssetError, NativePackageContext


def test_isolated_public_profile_provider_and_exact_native_rules(tmp_path):
    root = Path(__file__).resolve().parents[1]
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    for name in ("vn_tyrano_electron", "profile_mamiya_localization"):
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
        provider = manager.load("vn_tyrano_electron")
        bundle = manager.load("profile_mamiya_localization")
        profile = bundle.game_profiles["profile_mamiya_localization:steam-windows-english-and-raster-v1"]
        icons = bundle.game_profiles["profile_mamiya_localization:steam-windows-1394930-launcher-icons"]
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for field, register in (
            ("archive_codecs", assets.register_archive_codec),
            ("package_codecs", assets.register_package_codec),
            ("image_codecs", assets.register_image_codec),
            ("formats", formats.register),
        ):
            for codec in getattr(provider, field).values():
                register(codec)
        assert profile.version == "1.3.0"
        assert profile.source_locales == ("en",)
        for recipe in (profile, icons):
            assert profile_capabilities(recipe, assets, formats) == dict(
                read=True, write=True, reason=None
            )
        validate_source_locale(profile, NativePackageContext("en", "pl"))
        with pytest.raises(GameAssetError):
            validate_source_locale(profile, NativePackageContext("ja", "pl"))
        validate_source_locale(
            profile, NativePackageContext("ja", "pl"), import_kinds=["image"]
        )
        rules = profile.sources[0].rules
        for name, codec in (
            ("tyrano/images/system/nextpage.gif", "vn_tyrano_electron:apng"),
            ("tyrano/images/system/nextpage.png", "vn_tyrano_electron:apng"),
            (
                "tyrano/images/system/bg_config.jpg",
                "vn_tyrano_electron:chromium-jpeg-png-lossless",
            ),
            (
                "data/scenario/300_outgame/config.ks",
                "vn_tyrano_electron:ks-native-english-ui",
            ),
            (
                "data/scenario/002_chapter/02_df.ks",
                "vn_tyrano_electron:ks-terminal-else-english-ui",
            ),
            (
                "tyrano/images/system/nextpage2.gif",
                "vn_tyrano_electron:chromium-gif-png-lossless",
            ),
            (
                "data/image/config/c_btn.gif",
                "vn_tyrano_electron:chromium-gif-png-lossless",
            ),
        ):
            assert (
                _binding(ArchiveMember("owned", name, 1), rules).codec.codec_id == codec
            )
        for name in ("app.ico", "app.icns"):
            assert _binding(ArchiveMember("owned", name, 1), rules) is None
    finally:
        manager.shutdown()
