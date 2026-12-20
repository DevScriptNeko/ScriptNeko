# SPDX-License-Identifier: GPL-3.0-only
"""Create the optional local Steam STEINS;GATE profile from its reviewed glyph map."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_manifest import validate_manifest
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_library.paths import validated_local_root
from scriptneko.game_patches.steins_steam_full_mpk_delta import PROFILE, scope
from scriptneko.sdk import profile_from_dict
from tools.package_game_plugins import _publish_stage, new_profile_destination


TITLE = "profile_steins_gate_steam"
GLYPH_MAP_SHA = "b35a7b96009861dd44f1547b5e98385541fd729ded0858d6eb4847f32ddfadde"
RAW = {"codec_id":"vn_mages_container:mpk","version":"1.0.0",
       "config":{"variant":"mpk-2.0-raw-aligned2048-v1"}}


def config_for(glyph_map):
    with glyph_map.open("rb") as source:
        raw = source.read(65537)
    if sha256(raw).hexdigest()!=GLYPH_MAP_SHA:
        raise ValueError("The local glyph table fingerprint differs from the reviewed Steam table")
    charset = raw.decode("utf-8-sig").rstrip("\r\n")
    if len(charset)!=2895:
        raise ValueError("The local glyph table length differs from the reviewed Steam table")
    return {"variant":"sc3-explicit-charset-speakers-v1","charset":charset,
            "duplicate_policy":"last-code-v1","pua_policy":"opaque-native-code-v1"}


def create_descriptors(glyph_map):
    charset = config_for(glyph_map)
    sources=[]
    for name, carrier in scope().items():
        kind = carrier["native_kind"]
        archive = RAW
        if kind == "paired_sprite":
            archive = {"codec_id":"vn_mages_container:sg-steam-sprite-atlas-pairs","version":"1.0.0",
                       "config":{"variant":"steam-412830-4434295-sprite-pairs-v1"}}
            rule=("image","*.[pP][nN][gG]","vn_mages_container:sg-steam-sprite-png-with-opacity",
                  {"variant":"steam-412830-4434295-sprite-opacity-v1"})
        elif kind == "dialogue":
            rule=("dialogue","*.[sS][cC][xX]","vn_mages_sc3:sc3",charset)
        elif kind == "dxt5":
            rule=("image","*.[dD][dD][sS]","vn_mages_container:dds-bc3-recompress",
                  {"variant":"dds-legacy-dxt5-2d-single-mip-recompress-v1"})
        elif kind=="image":
            rule=("image","*.[pP][nN][gG]","vn_mages_container:png",{"format":"png"})
        else:
            raise ValueError("Unknown source carrier kind in the reviewed local recipe")
        asset,pattern,codec,settings = rule
        sources.append({"name":name,"sha256":carrier["sha256"],"archive":archive,
            "rules":[{"pattern":pattern,"kind":asset,"codec":{"codec_id":codec,"version":"1.0.0","config":settings}}]})
    assert len(sources)==6
    profile = {"profile_id":PROFILE[0],"version":PROFILE[1],
        "name":"STEINS;GATE Steam — local atlas and dialogue recipe","source_locales":["en"],
        "engine":"MAGES raw MPK 2.0 and SC3","edition":"Steam depot 412831, manifest 4434295",
        "vndb_id":"v2002","description":"Exact six raw MPKs with a separately supplied local glyph mapping.",
        "sources":sources}
    label = {key:profile[key] for key in ("profile_id","version","name","engine","edition","vndb_id")}
    label.update(platform="windows",distribution="steam")
    manifest = dict(id=TITLE,name=profile["name"],version=PROFILE[1],api_version=2,min_sdk="2.26.1",
        enabled_by_default=False,capabilities=["game_profiles"],game_profiles=[PROFILE[0]],
        game_profile_catalog="profile-catalog.json",game_profiles_file="profiles.json")
    return manifest, profile, label


def materialize(plugins_root, glyph_map):
    directory = validated_local_root(plugins_root)
    destination = new_profile_destination(directory, TITLE)
    manifest,profile,label = create_descriptors(glyph_map)
    with TemporaryDirectory(dir=directory,prefix=".steins-412830-profile-") as path:
        private = Path(path)/"profile"
        private.mkdir()
        files = {"plugin.json":manifest,"profiles.json":{"schema_version":1,"profiles":[profile]},
                 "profile-catalog.json":{"schema_version":1,"profiles":[label]}}
        for name,value in files.items():
            (private/name).write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        validate_manifest(manifest)
        assert read_profile_bundle(private,manifest)==(profile_from_dict(profile),)
        assert read_profile_catalog({"path":private,"manifest":manifest})=={PROFILE[0]:label}
        _publish_stage(private,destination)
    return destination


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--plugins",required=True,type=Path)
    cli.add_argument("--charset",required=True,type=Path)
    args=cli.parse_args()
    print(materialize(args.plugins,args.charset))
