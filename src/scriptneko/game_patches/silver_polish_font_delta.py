# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only C/X transport for the exact optional Silver Case font pair."""

from hashlib import sha256

from .delta import _check
from .delta_shifted_xor import encode, exact
from .errors import PatchError


PROFILE = ("profile_the_silver_case:windows-steam-exact-polish-author-ui-font2021", "2.9.0")
PAIR = "TheSilverCase_Data/"
ASSET, STREAM, LEVEL = (PAIR + leaf for leaf in ("resources.assets", "resources.assets.resS", "level1"))
PINS = {
    ASSET: (1669901012, "259bba03121c9be5f2a01501edf4bca975533d70602d3d173ea1b8a800f0a875"),
    STREAM: (1863299632, "beaacfb9dd305d5c450394431ca11026724b5f103724fa94a306341ecd81aab5"),
    LEVEL: (100892, "6cfb473fc3923832fd39ff723af5c5d40535fbfb23b595d9f779941d50f714d8"),
}
ASSET_HEADER = 492640
ASSET_TARGET = "78a7a0811bded2fe18e1d3d824f701b244122989bd5335a18c0d89d248d84cd8"
ATLAS_AT = 388420556
WIDTH, PIXELS = 1024, 2097152
TEXT_AT, TEXT_END = 95728, 96024
SLOTS = (
    (972, 2, 1017, 92), (679, 437, 721, 512), (393, 432, 436, 527), (142, 926, 181, 1005),
    (951, 558, 989, 647), (638, 926, 679, 1000), (974, 737, 1012, 814), (993, 258, 1021, 338),
    (974, 818, 1014, 912), (185, 927, 224, 1005), (973, 916, 1013, 1011), (305, 942, 344, 1020),
    (50, 920, 92, 1013), (683, 943, 726, 1018), (96, 920, 138, 1013), (730, 943, 773, 1018),
)


def applies(profile, item):
    if (profile.get("profile_id"), profile.get("version")) != PROFILE:
        return False
    name = item["name"]
    if name not in PINS or name != item["path"] or (item["original"]["size"], item["original"]["sha256"]) != PINS[name]:
        raise PatchError("invalid_outputs")
    return True


def validate_family(profile, files):
    if (profile.get("profile_id"), profile.get("version")) != PROFILE:
        return
    if {row["name"] for row in files} != set(PINS):
        raise PatchError("invalid_outputs")
    for row in files:
        applies(profile, row)
    modified = {row["name"] for row in files if row["original"] != row["output"]}
    if modified and not {ASSET, STREAM} <= modified:
        raise PatchError("invalid_outputs")


def same_spans(before, after, original, output):
    if len(before) != len(after):
        raise PatchError("invalid_outputs")
    start = None
    for ordinal, (old, new) in enumerate(zip(before, after, strict=True)):
        if old == new:
            if start is None:
                start = ordinal
        elif start is not None:
            yield original + start, output + start, ordinal - start
            start = None
    if start is not None:
        yield original + start, output + start, len(before) - start


def paired_atlas_spans(original, target, size):
    before, after = exact(original, ATLAS_AT, PIXELS), exact(target, size, PIXELS)
    expected = bytearray(before)
    for left, low, right, high in SLOTS:
        updated = False
        for row in range(low, high):
            start, stop = row * WIDTH + left, row * WIDTH + right
            filled = after[start:stop]
            if any(before[start:stop]):
                raise PatchError("source_changed")
            expected[start:stop] = filled
            updated |= any(filled)
        if not updated:
            raise PatchError("output_changed")
    if after != expected:
        raise PatchError("output_changed")
    return ((0, 0, size), *same_spans(before, after, ATLAS_AT, size))


def text_spans(original, target, size):
    before, after = exact(original, 0, size), exact(target, 0, size)
    if before[:TEXT_AT + 256] != after[:TEXT_AT + 256] or before[TEXT_END:] != after[TEXT_END:]:
        raise PatchError("output_changed")
    if before[TEXT_AT + 294:TEXT_END] != after[TEXT_AT + 294:TEXT_END]:
        raise PatchError("output_changed")
    try:
        replacement = after[TEXT_AT + 256:TEXT_AT + 294].decode("utf8")
    except UnicodeError as error:
        raise PatchError("output_changed") from error
    if not replacement.strip() or any(ord(c) < 32 or ord(c) == 127 for c in replacement):
        raise PatchError("output_changed")
    return tuple(same_spans(before, after, 0, 0))


def write(original, target, output, item, checkpoint=None, progress=None):
    name = item["name"]
    stock, original_pin = PINS[name]
    size = item["output"]["size"]
    expected_pin = item["output"]["sha256"]
    if item["original"]["sha256"] != original_pin:
        raise PatchError("source_changed")
    if name == ASSET:
        if (size, expected_pin) != (1669916176, ASSET_TARGET):
            raise PatchError("output_changed")
        head = ASSET_HEADER
        copies = (*same_spans(exact(original, 0, head), exact(target, 0, head), 0, 0),
                  (head, head, stock - head))
    elif name == STREAM:
        if size != stock + PIXELS:
            raise PatchError("output_changed")
        copies = paired_atlas_spans(original, target, stock)
    else:
        if size != stock:
            raise PatchError("output_changed")
        copies = text_spans(original, target, stock)
    result = encode(original, target, output, stock, size, copies, lambda: _check(checkpoint))
    if (result["original_sha256"], result["output_sha256"]) != (original_pin, expected_pin):
        raise PatchError("output_changed")
    if progress:
        progress(size)
    return result
