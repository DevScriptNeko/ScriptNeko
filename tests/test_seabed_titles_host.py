"""Owned SDK canonical guards for code context and non-English title fields."""

from hashlib import sha256
from io import BytesIO

import pytest

from tests.profile_paths import plugin_path
from scriptneko.sdk import GameAssetError, NativePackageContext
from scriptneko.game_assets import GameAssetRegistry, profile_from_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from plugins.vn_unity_container.seabed_scenario_complete import (
    SeaBedCompleteScenarioArchive,
)
from plugins.vn_unity_container.letter_xml_archive import SeaBedScenarioArchive
from plugins.vn_kirikiri import seabed_titles as mod
from tests.test_rewrite_unity_serialized import fixture
from tests.test_rewrite_unity_native_bundle import bundle
from tests.test_seabed_titles import native, owned_text


@pytest.mark.parametrize("case", ["first-code", "fbf-name", "foreign-title"])
def test_sdk_rejects_ignored_native_metadata_replacement(tmp_path, monkeypatch, case):
    if case == "first-code":
        original = native("[iscript]\nOwned code without closing block\n", "OwnedCode")
        changed = original.replace(
            "Owned code".encode("utf-16-le"), "Other code".encode("utf-16-le")
        )
    elif case == "fbf-name":
        original = native(
            '@macro name="fbfstoretitle"\n@eval exp="f.owned=mp.eng"\n@endmacro\n',
            "FBFMacro",
        )
        monkeypatch.setattr(mod, "MACRO_SHA256", sha256(original).hexdigest())
        changed = original.replace(b"FBFMacro", b"AltMacro")
    else:
        original = native(owned_text())
        changed = original.replace(
            "Opaque title".encode("utf-16-le"), "Secret title".encode("utf-16-le")
        )
    fmt, archive = mod.SeaBedEnglishTitles(), SeaBedCompleteScenarioArchive()
    cfg = {"variant": mod.VARIANT}
    acfg = {"variant": archive.variant}
    assert (
        original != changed
        and fmt.parse(original, cfg).units == fmt.parse(changed, cfg).units
    )
    serialized, _, _ = fixture(
        [(1, 49, original), (2, 1, b"owned opaque body")],
        version=22,
        unity_version="2022.1.20f1",
    )
    raw = bundle([("CAB-owned", serialized)], method=3, engine="2022.1.20f1")
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(archive)
    formats.register(fmt)
    profile = profile_from_dict(
        dict(
            profile_id="owned:seabed-canonical",
            version="1.0.0",
            name="Owned",
            engine="Owned",
            edition="Owned",
            sources=[
                dict(
                    name="owned.bundle",
                    sha256=sha256(raw).hexdigest(),
                    archive=dict(
                        codec_id=archive.codec_id, version=archive.version, config=acfg
                    ),
                    rules=[
                        dict(
                            pattern="*.textasset",
                            kind="dialogue",
                            codec=dict(
                                codec_id=fmt.format_id, version=fmt.version, config=cfg
                            ),
                        )
                    ],
                )
            ],
        )
    )
    work = create_workspace(
        {"owned.bundle": BytesIO(raw)},
        profile,
        tmp_path / "work",
        assets,
        formats,
        context=NativePackageContext("en", "pl"),
        reserve_bytes=0,
    )
    path = work.manifest["assets"][0]["document_path"]
    with pytest.raises(GameAssetError):
        export_workspace(
            work.root,
            tmp_path / "rejected",
            assets,
            formats,
            document_replacements={path: changed},
            reserve_bytes=0,
        )
    accepted = export_workspace(
        work.root, tmp_path / "noop", assets, formats, reserve_bytes=0
    )
    assert (accepted.root / "owned.bundle").read_bytes() == raw


def test_legacy_and_complete_archive_variants_remain_disjoint():
    legacy, complete = SeaBedScenarioArchive(), SeaBedCompleteScenarioArchive()
    assert legacy.max_archive == 32 * 1024**2 and complete.max_archive == 128 * 1024**2
    with pytest.raises(GameAssetError):
        legacy.validate_config({"variant": complete.variant})
    with pytest.raises(GameAssetError):
        complete.validate_config({"variant": legacy.variant})


def test_isolated_registered_complete_scenario_and_title_provider(tmp_path):
    from pathlib import Path
    import shutil

    from plugin_manager import PluginManager

    root = Path(__file__).resolve().parents[1]
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    for name in ("vn_unity_container", "vn_kirikiri"):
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
        unity = manager.load("vn_unity_container")
        kirikiri = manager.load("vn_kirikiri")
        archive = unity.archive_codecs[SeaBedCompleteScenarioArchive.codec_id]
        formatter = kirikiri.formats["vn_kirikiri:seabed-en-story-titles"]
        assert archive.version == formatter.version == "1.0.0"
        archive.validate_config({"variant": SeaBedCompleteScenarioArchive.variant})
        formatter.validate_config(
            {"variant": "seabed-english-story-literal-titles-v1"}
        )
    finally:
        manager.shutdown()
