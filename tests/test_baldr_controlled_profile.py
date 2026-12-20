# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json, shutil

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import (
    create_workspace,
    export_workspace,
    profile_capabilities,
)
from scriptneko.sdk import NativePackageContext, encode_rgba_png
from tests.test_nexas_native import script, pac

ROOT = Path(__file__).resolve().parents[1]


def test_isolated_controlled_profile_and_owned_mixed_native_export(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    for name in ("vn_nexas", "profile_baldr_sky"):
        shutil.copytree(
            plugin_path(ROOT / "plugins", name),
            plugins / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    manifest = json.loads((plugins / "profile_baldr_sky/plugin.json").read_text())
    validate_manifest(manifest)
    profiles = {profile.profile_id: profile for profile in
                read_profile_bundle(plugins / "profile_baldr_sky", manifest)}
    prior = profiles["profile_baldr_sky:windows-steam-en-dialogue-graphics-v1"]
    profile = profiles["profile_baldr_sky:windows-steam-en-dialogue-graphics-mek-v2"]
    assert (prior.version, profile.version) == ("1.3.0", "1.4.0")
    assert len(profile.sources) == 11 and prior.sources == profile.sources[:-1]
    sources = {source.name: source for source in profile.sources}
    assert sources["Dive1/Visual.pac"].archive.codec_id == "vn_nexas:pac3-zlib"
    assert len(sources["Config.pac"].rules) == 11
    assert len(sources["Dat.pac"].rules) == 88
    assert {rule.codec.codec_id for rule in sources["Config.pac"].rules} == {
        "vn_nexas:baldr-config-literal-tables"
    }
    assert sum(rule.codec.codec_id == "vn_nexas:fil-byte-plane"
               for rule in sources["System.pac"].rules) == 26
    ref = profile.sources[0].rules[0].codec
    assert ref.codec_id == "vn_nexas:controlled-literal-messages"
    assert len(ref.config["voice_suffix_ids"]) == 515
    manager = PluginManager(
        plugins, data_root=tmp_path / "data", config_getter=lambda: {}
    )
    try:
        assert not manager.discovery_errors
        provider = manager.load("vn_nexas")
        data = manager.load("profile_baldr_sky")
        assert set(provider.formats) == {
            "vn_nexas:literal-messages",
            "vn_nexas:controlled-literal-messages",
            "vn_nexas:baldr-config-literal-tables",
            "vn_nexas:baldr-mek-description",
        }
        current = data.game_profiles[profile.profile_id]
        assets = GameAssetRegistry()
        formats = FormatRegistry()
        for field, register in (
            ("formats", formats.register),
            ("archive_codecs", assets.register_archive_codec),
            ("image_codecs", assets.register_image_codec),
        ):
            for codec in getattr(provider, field).values():
                register(codec)
        assert profile_capabilities(current, assets, formats) == {
            "read": True,
            "write": True,
            "reason": None,
        }
        text = pac(
            (
                (
                    b"Owned.bin",
                    script(b"@v12345678Owned \x1b text @rbase@reading@"),
                    True,
                ),
                (b"keep.dat", b"owned opaque text sibling", False),
            )
        )
        png = encode_rgba_png(1, 1, b"\x10\x20\x30\xff")
        image = pac(
            (
                (b"Owned.png", png, False),
                (b"keep.dat", b"owned opaque image sibling", False),
            )
        )
        originals = {"Script.pac": text, "Bmp.pac": image}
        owned = replace(
            current,
            profile_id="owned:baldr",
            sources=tuple(
                replace(s, sha256=sha256(originals[s.name]).hexdigest())
                for s in current.sources[:2]
            ),
        )
        work = create_workspace(
            {n: BytesIO(v) for n, v in originals.items()},
            owned,
            tmp_path / "work",
            assets,
            formats,
            context=NativePackageContext("en", "pl"),
            reserve_bytes=0,
        )
        noop = export_workspace(
            work.root, tmp_path / "noop", assets, formats, reserve_bytes=0
        )
        assert all((noop.root / n).read_bytes() == v for n, v in originals.items())
        doc_item = next(a for a in work.manifest["assets"] if a["kind"] == "dialogue")
        image_item = next(a for a in work.manifest["assets"] if a["kind"] == "image")
        document = formats.parse(
            ref.codec_id,
            (work.root / doc_item["document_path"]).read_bytes(),
            ref.config,
        )
        native = formats.render(
            document,
            {
                u.key: u.source.replace("Owned", "Changed length")
                for u in document.units
            },
            ref.config,
        )
        frame = image_item["frames"][0]
        output = export_workspace(
            work.root,
            tmp_path / "edited",
            assets,
            formats,
            document_replacements={doc_item["document_path"]: native},
            image_replacements={
                frame["image_path"]: encode_rgba_png(1, 1, b"\x40\x50\x60\xff")
            },
            reserve_bytes=0,
        )
        codec = assets.get_archive_codec("vn_nexas:pac4", "1.0.0")
        for source in owned.sources:
            with (output.root / source.name).open("rb") as stream:
                index = codec.inspect(stream, source.archive.config)
                out = BytesIO()
                codec.read_member(stream, index, "1", out, source.archive.config)
                assert out.getvalue() == (
                    b"owned opaque text sibling"
                    if source.name == "Script.pac"
                    else b"owned opaque image sibling"
                )
    finally:
        assert manager.shutdown() == []
