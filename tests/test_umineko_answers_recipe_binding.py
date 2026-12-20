# SPDX-License-Identifier: GPL-3.0-only
"""The real data recipe must bind special BMP members without overlap."""

import json
from pathlib import Path
from types import SimpleNamespace

from tests.profile_paths import plugin_path
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import _binding


def test_special_native_bmp_members_have_exactly_one_editable_binding():
    package = plugin_path(
        Path(__file__).resolve().parents[1] / "plugins", "profile_umineko_answers_localization"
    )
    manifest = json.loads((package / "plugin.json").read_bytes())
    profiles = read_profile_bundle(package, manifest)
    assert {profile.profile_id for profile in profiles} == set(manifest["game_profiles"])
    for profile in profiles:
        archive = next(source for source in profile.sources if source.name == "arc.nsa")
        for name in (
            "bmp/ber_sys/hinto_mode/back.bmp",
            "bmp/ber_sys/input_mode/cha_btn_back.bmp",
        ):
            rule = _binding(SimpleNamespace(name=name), archive.rules)
            assert rule.codec.codec_id == "vn_ponscripter:bmp-counted-tail2", profile.profile_id
        rule = _binding(SimpleNamespace(name="bmp/owned-ordinary.bmp"), archive.rules)
        assert rule.codec.codec_id == "vn_ponscripter:raster", profile.profile_id
