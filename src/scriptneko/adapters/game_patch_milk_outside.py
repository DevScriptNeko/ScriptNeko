# SPDX-License-Identifier: GPL-3.0-only
"""Prepared movie merge for the English Milk Outside archive."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_sound_drop_core import capture, member_pin, merge_verified, require, verify_stream
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly

from .game_patch_milk_outside_guard import MEMBERS, tools, validate


PROFILE = ("profile_milk_outside_a_bag_localization:steam-windows-en-v2", "2.0.0")
ARCHIVE = "game/archive.rpa"
SOURCE = (707_395_822, "cf8b18b3b55e852aa9d1d31a81995280ed336834db98c76deb1d1ce8b98bef79")
CONFIG = {"variant": "rpa-3.0-python2-single-segment-v1"}
FOLDER = "scriptneko-milk-outside"
ROUTES = {f"{FOLDER}/{member}": member for member in MEMBERS}
MAX_MOVIE = 224 * 1024**2
MAX_RPA = SOURCE[0] + (len(MEMBERS) + 1) * MAX_MOVIE


def selections(plan, extras):
    chosen = [row for row in extras if row["path"].split("/")[0].casefold() == FOLDER]
    if not chosen:
        return {}
    require(len({row["path"] for row in chosen}) == len(chosen) and all(row["path"] in ROUTES for row in chosen),
            "Choose unique prepared Milk Outside English movie paths.", "conflict")
    sources = [row for row in plan["files"] if row["name"] == row["path"] == ARCHIVE]
    require(len(sources) == 1 and (sources[0]["size"], sources[0]["sha256"]) == SOURCE,
            "Prepared Milk Outside movies require the exact English archive.", "lineage")
    require(all(0 < row["size"] <= MAX_MOVIE for row in chosen), "Prepared Milk Outside movie exceeds its size bound.", "limit")
    return {ROUTES[row["path"]]: row for row in chosen}


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    require((profile["profile_id"], profile["version"]) == PROFILE,
            "Select the exact Milk Outside English recipe.", "lineage")
    output_rows = [row for row in outputs if row["name"] == ARCHIVE]
    require(len(output_rows) == 1, "Prepared movies require an eligible native RPA export.", "lineage")
    exported, = output_rows
    require(0 < exported["size"] <= MAX_RPA, "Exported RPA exceeds its size bound.", "limit")
    required = exported["size"] + 2 * sum(row["size"] for row in chosen.values()) + MAX_MOVIE
    require(disk_usage(scratch).free >= required, "Insufficient space for Milk Outside prepared media.", "limit")
    paths = [Path(originals[ARCHIVE]), Path(exported["path"])]
    with ExitStack() as stack:
        room = Path(stack.enter_context(TemporaryDirectory(dir=scratch, prefix="sn-milk-outside-media-")))
        binaries = stack.enter_context(tools.trusted_tools(check))
        provider = stack.enter_context(runtime.plugins.operation("vn_renpy_container", invocation=_scope()))
        codec = provider.archive_codecs["vn_renpy_container:rpa3-py2"]
        stock, edited = [stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True,
                                                          writable_parents=True)) for path in paths]
        verify_stream(stock, SOURCE[0], dict(zip(("size", "sha256"), SOURCE)), check,
                      "The Milk Outside original changed.")
        verify_stream(edited, MAX_RPA, {key: exported[key] for key in ("size", "sha256")}, check,
                      "The Milk Outside export changed.")
        stock.seek(0)
        edited.seek(0)
        stock_index, export_index = (codec.inspect(stream, CONFIG) for stream in (stock, edited))
        require([(m.key, m.name) for m in stock_index.members] == [(m.key, m.name) for m in export_index.members],
                "The Milk Outside exported member identities changed.", "conflict")
        native = {member.name: member for member in stock_index.members}
        edited_native = {member.name: member for member in export_index.members}
        require(set(chosen) <= native.keys(), "Stock Milk Outside movie members are missing.", "lineage")
        replacements = {}
        for index, (name, row) in enumerate(chosen.items()):
            before, after = room / f"original-{index}.mkv", room / f"prepared-{index}.mkv"
            stock_pin = member_pin(codec, stock, native[name], check)
            export_pin = member_pin(codec, edited, edited_native[name], check)
            require(stock_pin == export_pin and stock_pin[1] == MEMBERS[name][0],
                    "The Milk Outside movie member already differs from the selected original.", "source_changed")
            capture(codec, stock, stock_index, native[name], before)
            checked_copy(row["source"], after, {key: row[key] for key in ("size", "sha256")},
                         MAX_MOVIE, check, code="upload_changed")
            validate(before, after, name, room, check, binaries)
            replacements[edited_native[name].key] = after
            before.unlink()
        target = room / "archive.rpa"
        metadata = merge_verified(codec, edited, export_index, replacements, target, check)
        require(metadata["size"] <= MAX_RPA, "Merged Milk Outside RPA exceeds its size bound.", "limit")
        yield ([dict(row, path=target, **metadata) if row["name"] == ARCHIVE else row for row in outputs],
               [row for row in extras if row["path"] not in ROUTES])
