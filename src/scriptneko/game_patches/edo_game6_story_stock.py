# SPDX-License-Identifier: GPL-3.0-only
"""Stock fingerprints and the bounded Edo GAME6 story writer."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

from plugins.vn_dwpack.archive import VARIANT, DwPackArchive, directory, member_data
from plugins.vn_hakuoki_fixed_controls.quote_interiors import EdoQuoteInteriors
from plugins.vn_hakuoki_gallery.gallery_tid import VARIANT as IMAGE
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact


GALLERY, STORY = "data/GAME00006.pac", "data/STORY00000.pac"
PINS = {
    GALLERY: {"size": 1_575_715_035, "sha256": "879150cfb022d6e712221144a589caf55559fc8df3218df8084d29ba2fc7bdbf"},
    STORY: {"size": 16_229_816, "sha256": "53823c403abde5e7e3911e10ff16bb73eebc118215c86e78b029da1eeb55a788"},
}
STORY_LEAF, NAMED = "script/en/102.dat", "line-0283912-0"
IMAGE_CONFIG, STORY_CONFIG, PAC_CONFIG = {"variant": IMAGE}, {"edition": "edo"}, {"variant": VARIANT}


def require(condition):
    if not condition:
        raise PatchError("invalid_outputs")


def validate_plan(plan, outputs, extras):
    inputs = plan["files"]
    require(not extras and len(inputs) == len(outputs) == len(PINS)
            and {row["name"] for row in inputs} == {row["name"] for row in outputs} == set(PINS))
    for row in inputs:
        original = PINS[row["name"]]
        if row["path"] != row["name"] or any(row[key] != value for key, value in original.items()):
            raise PatchError("source_changed")
    return True


def story_copies(original, target, original_size, output_size):
    before, _, _ = directory(original)
    after, _, _ = directory(target)
    slot = 1
    require(len(before) == len(after) == 188 and before[slot].name == after[slot].name == STORY_LEAF)
    old, new = before[slot], after[slot]
    require(new.offset == original_size and output_size == original_size + new.stored and old.compressed == new.compressed == 1)
    codec = EdoQuoteInteriors()
    baseline = codec.parse(member_data(original, old), STORY_CONFIG)
    changed = codec.parse(member_data(target, new), STORY_CONFIG)
    originals = {unit.key: unit for unit in baseline.units}
    edits = {unit.key: unit.source for unit in changed.units if unit.source != originals[unit.key].source}
    require(set(edits) == {NAMED} and originals[NAMED].speaker)
    require(changed.units == tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in baseline.units))
    require(codec.render(baseline, edits, STORY_CONFIG) == changed.raw)
    writer = DwPackArchive()
    with BytesIO() as verification:
        writer.rebuild(original, writer.inspect(original, PAC_CONFIG), {f"member-{slot:05d}": BytesIO(changed.raw)},
                       verification, PAC_CONFIG)
        require(verification.getbuffer() == exact(target, 0, output_size))
    return [(0, 0, old.record), (old.record + 16, old.record + 16, original_size - old.record - 16)]


def write(item, original, target, output, checkpoint):
    name = item["name"]
    require(name in PINS and item["original"] == PINS[name] and item["path"] == name)
    old_size, new_size = item["original"]["size"], item["output"]["size"]
    require(name == STORY)
    copies = story_copies(original, target, old_size, new_size)
    result = encode(original, target, output, old_size, new_size, copies, checkpoint)
    if (result["literal_bytes"] or result["original_sha256"] != item["original"]["sha256"]
            or result["output_sha256"] != item["output"]["sha256"]):
        raise PatchError("output_changed")
    return result
