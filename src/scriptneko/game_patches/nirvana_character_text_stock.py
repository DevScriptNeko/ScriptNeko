# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for short native nirvanA 1.3 text files."""

from hashlib import sha256

from scriptneko.game_patches import short_resize_stock_delta as resize, short_stock_delta as fixed
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.errors import PatchError


ROOT = "AI_TheSomniumFiles2_Data/StreamingAssets/Text/"
SHORT = {resize.ALGORITHM: resize, fixed.ALGORITHM: fixed}
IDENTITIES = {
    ("profile_somnium2_typed:manual-en-typed-roles", "1.0.0"): "en",
    ("profile_somnium2_typed:manual-ja-typed-roles", "1.0.0"): "ja",
    ("profile_somnium2_typed:manual-zh-hans-typed-roles", "1.0.0"): "zh_CN",
    ("profile_somnium2_typed:manual-zh-hant-typed-roles", "1.0.0"): "zh_TW",
    ("profile_somnium2_typed:manual-en-ai-sight", "1.4.0"): "en",
    ("profile_somnium2_typed:manual-ja-ai-sight", "1.4.0"): "ja",
    ("profile_somnium2_typed:manual-zh-hans-ai-sight", "1.4.0"): "zh_CN",
    ("profile_somnium2_typed:manual-zh-hant-ai-sight", "1.4.0"): "zh_TW",
    ("profile_somnium2_typed:manual-en-variable-roles", "1.3.0"): "en",
    ("profile_somnium2_typed:manual-ja-variable-roles", "1.3.0"): "ja",
    ("profile_somnium2_typed:manual-zh-hans-variable-roles", "1.3.0"): "zh_CN",
    ("profile_somnium2_typed:manual-zh-hant-variable-roles", "1.3.0"): "zh_TW",
    ("profile_somnium2_typed:manual-en-scene-choices", "1.2.0"): "en",
    ("profile_somnium2_typed:manual-ja-scene-choices", "1.2.0"): "ja",
    ("profile_somnium2_typed:manual-zh-hans-scene-choices", "1.2.0"): "zh_CN",
    ("profile_somnium2_typed:manual-zh-hant-scene-choices", "1.2.0"): "zh_TW",
    ("profile_somnium2_typed:manual-en-metadata-labels", "1.1.0"): "en",
    ("profile_somnium2_typed:manual-ja-metadata-labels", "1.1.0"): "ja",
    ("profile_somnium2_typed:manual-zh-hans-metadata-labels", "1.1.0"): "zh_CN",
    ("profile_somnium2_typed:manual-zh-hant-metadata-labels", "1.1.0"): "zh_TW",
    ("profile_somnium2_character_names:en-native-character-ids-and-lighting", "1.3.0"): "en",
    ("profile_somnium2_character_names:ja-native-character-ids", "1.3.0"): "ja",
    ("profile_somnium2_character_names:zh-hans-native-character-ids", "1.3.0"): "zh_CN",
    ("profile_somnium2_character_names:zh-hant-native-character-ids", "1.3.0"): "zh_TW",
}


def selected(profile, plan, exported):
    locale = IDENTITIES.get((profile.get("profile_id"), profile.get("version")))
    if locale is None:
        return {}
    prefix = ROOT + locale + "/"
    sources = {}
    for package in profile["sources"]:
        if not any(row["kind"] == "dialogue" for row in package["rules"]):
            continue
        for row in package.get("files", (package,)):
            name = row["name"]
            if name.startswith(prefix) and "/" not in name[len(prefix):]:
                sources[name] = row["sha256"]
    result = {}
    for row in plan["files"]:
        name, size = row["name"], row["size"]
        if name not in sources or row["sha256"] == exported[name]["sha256"]:
            continue
        if row["path"] != name or sources[name] != row["sha256"]:
            raise PatchError("source_changed")
        if size >= BLOCK:
            continue
        after = exported[name]["size"]
        if 0 < size == after:
            result[name] = fixed.ALGORITHM
        elif resize.valid_sizes(size, after):
            result[name] = resize.ALGORITHM
        else:
            raise PatchError("invalid_outputs")
    return result


def read_verified(stream, expected, code, checkpoint):
    if checkpoint:
        checkpoint()
    raw = stream.read(expected["size"] + 1)
    if len(raw) != expected["size"] or sha256(raw).hexdigest() != expected["sha256"]:
        raise PatchError(code)
    return raw


def write(algorithm, item, original, target, budget, checkpoint, report):
    stock = read_verified(original, item["original"], "source_changed", checkpoint)
    edited = read_verified(target, item["output"], "output_changed", checkpoint)
    budget.write(SHORT[algorithm].encode(stock, edited))
    if report:
        report(len(edited))
    return {"original_sha256": item["original"]["sha256"], "output_sha256": item["output"]["sha256"]}
