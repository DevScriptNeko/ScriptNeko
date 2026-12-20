# SPDX-License-Identifier: GPL-3.0-only
"""Create the optional STEINS;GATE second-opening profile from a local glyph table."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_manifest import validate_manifest
from scriptneko.adapters.steins_original_op2_credits import PROFILE, SLOTS
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_library.paths import validated_local_root
from scriptneko.sdk import profile_from_dict
from tools.materialize_steins_gate_steam_profile import create_descriptors
from tools.package_game_plugins import _publish_stage, new_profile_destination


def recipe(glyph):
    _, base, _=create_descriptors(glyph)
    base.update(profile_id=PROFILE[0],version=PROFILE[1],name="STEINS;GATE Steam — prepared second opening",
                description="Independent second opening profile with a locally prepared video-only credit interval.")
    base["sources"].extend({"name":slot.path,"sha256":slot.expected["sha256"],
        "archive":{"codec_id":"resource_loose_raster:single-file","version":"1.0.0","config":{"member_name":slot.path}},
        "rules":[{"pattern":slot.path,"kind":"passthrough"}]} for slot in SLOTS.values())
    profile_from_dict(base)
    return base


def materialize(plugins, glyph):
    root=validated_local_root(plugins)
    owner=PROFILE[0].split(":",1)[0]
    destination = new_profile_destination(root, owner)
    data=recipe(glyph)
    label={name:data[name] for name in ("profile_id","version","name","engine","edition","vndb_id")}
    label.update(platform="windows",distribution="steam")
    manifest=dict(id=owner,name=data["name"],version=PROFILE[1],api_version=2,min_sdk="2.26.1",
        enabled_by_default=False,capabilities=["game_profiles"],game_profiles=[PROFILE[0]],
        game_profiles_file="profiles.json",game_profile_catalog="profile-catalog.json")
    with TemporaryDirectory(dir=root,prefix=".steins-paired-credits-") as path:
        temporary=Path(path)/"candidate"
        temporary.mkdir()
        for name,payload in (("plugin.json",manifest),("profiles.json",{"schema_version":1,"profiles":[data]}),
            ("profile-catalog.json",{"schema_version":1,"profiles":[label]})):
            (temporary/name).write_text(json.dumps(payload,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        validate_manifest(manifest)
        assert read_profile_bundle(temporary,manifest)==(profile_from_dict(data),)
        assert read_profile_catalog({"path":temporary,"manifest":manifest})=={PROFILE[0]:label}
        _publish_stage(temporary,destination)
    return destination


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--plugins",type=Path,required=True)
    cli.add_argument("--charset",type=Path,required=True)
    args=cli.parse_args()
    print(materialize(args.plugins,args.charset))
