# SPDX-License-Identifier: GPL-3.0-only
"""Detached ordinary patch-authoring route for exact nirvanA baked-light DDS."""
from collections import defaultdict
from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from plugins.vn_unity_container.nosleep_hdr_dds import BC6H_UF16, DDS_HEADER_SIZE, NativeLayout
from scriptneko.adapters.game_patch_nosleep_hdr import upload_bytes
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.reader import hash_stream

from scriptneko.game_assets.plugins import _scope
from scriptneko.sdk import GameAssetError

FAMILY = 'profile_somnium2_character_names'
PROFILE = 'profile_somnium2_character_names:en-native-character-ids-and-lighting', '1.3.0'
PROVIDER = 'vn_unity_container'
ARCHIVE = 'vn_unity_container:somnium2-lighting-cohort'
CAP = 512 * 1024**2
PREFIX = "scriptneko-nirvana-lighting-cohort"
RANGES = "nirvana_lighting_cohort_copy_ranges"
EVIDENCE = Path(__file__).with_name("nirvana_lighting_cohort_stock.json")
EVIDENCE_PIN = "99ccaf27df681449a7206d5bc8efb85d3a2b38a1c56f697df0cafed7a6e3512f"


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def path_for(name, key):
    token = sha256(name.encode("ascii")).hexdigest()[:20]
    return f"{PREFIX}/{token}/light-{key}.dds"


@lru_cache(maxsize=1)
def catalogue():
    encoded = EVIDENCE.read_bytes()
    require(len(encoded) <= 128 * 1024 and sha256(encoded).hexdigest() == EVIDENCE_PIN,
            "nirvanA HDR stock manifest changed", "lineage")
    bundles = json.loads(encoded)
    uploads = {}
    for name, row in bundles.items():
        for key, slot in row["slots"].items():
            layout = NativeLayout(slot["width"], slot["height"], slot["mips"], BC6H_UF16)
            path = path_for(name, key)
            require(path not in uploads and 0 < row["size"] < CAP, "Invalid nirvanA HDR slot manifest", "lineage")
            uploads[path] = (name, key, DDS_HEADER_SIZE + sum(layout.spans))
    require(len(bundles) == 127 and len(uploads) == 194, "Incomplete nirvanA HDR slot manifest", "lineage")
    return bundles, uploads


def identity(profile):
    return profile.get("profile_id"), profile.get("version")


def stock(expected):
    return {field: expected[field] for field in ("size", "sha256")}


def selections(plan, extras, get_profile):
    wanted = [row for row in extras if row["path"].partition("/")[0].casefold() == PREFIX]
    if not wanted:
        return {}
    require(identity(get_profile()) == PROFILE, "Prepared lighting DDS requires the cohort recipe", "lineage")
    bundles, paths = catalogue()
    by_path = {}
    for record in plan["files"]:
        if record["name"] == record["path"]:
            require(record["name"] not in by_path, "Duplicate prepared stock carrier", "lineage")
            by_path[record["name"]] = record
    result = defaultdict(dict)
    for row in wanted:
        path = row["path"]
        require(path in paths, "Unknown prepared lighting DDS slot")
        name, key, size = paths[path]
        require(key not in result[name] and row["size"] == size, "Wrong prepared lighting DDS length or duplicate slot")
        require(name in by_path and stock(by_path[name]) == stock(bundles[name]),
                "Select the exact stock carrier in the project before preparing DDS", "lineage")
        result[name][key] = row
    return dict(result)


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, room, checkpoint):
    groups = selections(plan, extras, lambda: profile)
    if not groups:
        yield outputs, extras
        return
    bundles, _ = catalogue()
    changed, absorbed = {}, set()
    present = {row["name"]: row for row in outputs}
    with TemporaryDirectory(dir=room, prefix="nirvana-lighting-cohort-") as directory:
        with runtime.plugins.operation(PROVIDER, invocation=_scope()) as registered:
            codec = registered.archive_codecs.get(ARCHIVE)
            require(codec is not None and codec.version == '1.0.0', 'Lighting provider changed', 'lineage')
            for i, (name, group) in enumerate(groups.items()):
                checkpoint()
                require(name in present and name in originals, "Prepared lighting carrier absent in the native export", "lineage")
                current = present[name]
                exact = stock(bundles[name])
                require(stock(current) == exact, "Edit ordinary PNGs in a different bundle from prepared lighting", "conflict")
                baseline = Path(originals[name])
                exported = Path(current["path"])
                path = Path(directory) / f"{i:03d}.bundle"
                with (open_readonly(baseline.parent, baseline.name, prevent_changes=True, writable_parents=True) as original,
                      open_readonly(exported.parent, exported.name, prevent_changes=True, writable_parents=True) as candidate,
                      path.open("x+b") as output):
                    require(hash_stream(original, CAP, checkpoint) == hash_stream(candidate, CAP, checkpoint) == exact,
                            "Prepared lighting stock bytes changed", "source_changed")
                    uploads = {key: upload_bytes(item, checkpoint) for key, item in group.items()}
                    ranges = codec.merge_cohort_dds(original, bundles[name]["slots"], uploads, output, checkpoint)
                    output.seek(0)
                    final = hash_stream(output, CAP, checkpoint)
                changed[name] = {key: value for key, value in current.items() if key not in ("copy_ranges", "residual_blocks")}
                changed[name].update(path=path, **{RANGES: ranges}, **final)
                absorbed.update(item["path"] for item in group.values())
        yield [changed.get(row["name"], row) for row in outputs], [row for row in extras if row["path"] not in absorbed]


@contextmanager
def after(previous, runtime, profile, plan, outputs, originals, extras, room, checkpoint):
    with previous(runtime, profile, plan, outputs, originals, extras, room, checkpoint) as (native_outputs, pending):
        with prepare(runtime, profile, plan, native_outputs, originals, pending, room, checkpoint) as value:
            yield value


def delta(profile, item, record, original, target, output, checkpoint, progress):
    bundles, _ = catalogue()
    name = item["name"]
    require(identity(profile) == PROFILE and name == item["path"] and name in bundles
            and item["original"] == stock(bundles[name]), "Prepared lighting stock delta differs", "lineage")
    note = encode(original, target, output, item["original"]["size"], item["output"]["size"], record[RANGES], checkpoint)
    require(note["literal_bytes"] == 0, "Prepared lighting requires the exact stock archive")
    progress(item["output"]["size"])
    return note

