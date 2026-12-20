# SPDX-License-Identifier: GPL-3.0-only
"""Strict writer for the manually selected Black Butterfly Chinese patch profile."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from scriptneko.game_patches.black_butterfly_zh_hans_pins import STOCK
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError


PROFILE = ("profile_psychedelica_black_butterfly_cjk:windows-steam-865820-zh-hans-v1", "1.1.0")
STORY = "Data/CHN/Script/Script.pck"
FONT = "Data/CHN/FontC0.pck"
GRAPHIC = "Data/CHN/Menu/MV002.tex"
TARGET_LOCALE = "en"
OUTPUT_LIMITS = {STORY: 16 * 1024**2, FONT: 12 * 1024**2, GRAPHIC: 2 * 1024**2}
FONT_MEMBER = "Font_data0.tex"


def pin(row):
    return row["size"], row["sha256"]


def selected(profile, plan, outputs, extras, locale, *, identity=PROFILE, source_locale='zh-Hans',
             stock=STOCK, output_limits=OUTPUT_LIMITS):
    if (profile.get("profile_id"), profile.get("version")) != identity:
        return False
    sources = plan["files"]
    by_name = {row["name"]: row for row in outputs}
    if (extras or locale != TARGET_LOCALE or tuple(profile.get("source_locales", ())) != (source_locale,)
            or len(sources) != len(stock) or len(outputs) != len(stock) or set(by_name) != set(stock)
            or {row["name"] for row in sources} != set(stock)):
        raise PatchError("invalid_outputs")
    for row in sources:
        name = row["name"]
        if row["path"] != name or pin(row) != stock[name]:
            raise PatchError("source_changed")
        delivery = by_name[name]
        delivery_path = delivery.get("path")
        suffix = tuple(name.split("/"))
        if (not isinstance(delivery_path, Path) or not delivery_path.is_absolute()
                or delivery_path.parts[-len(suffix):] != suffix):
            raise PatchError("invalid_outputs")
        if pin(delivery) != stock[name] and (
                name not in output_limits or not 2 * BLOCK <= delivery["size"] <= output_limits[name]):
            raise PatchError("invalid_outputs")
    return True


def texture_change(original, target, codec, config):
    source = codec.decode(original, config)
    revised = codec.decode(target, config)
    if len(source.frames) != 1 or len(revised.frames) != 1:
        raise PatchError("invalid_outputs")
    old, = source.frames
    new, = revised.frames
    if (old.frame_id, old.width, old.height) != (new.frame_id, new.width, new.height) or old.png == new.png:
        raise PatchError("invalid_outputs")
    return codec.encode(source, {old.frame_id: new.png}, config)


def story_change(original, target, codec):
    before = codec.parse(original, codec.config)
    after = codec.parse(target, codec.config)
    if [(unit.key, unit.speaker, unit.order) for unit in before.units] != [
            (unit.key, unit.speaker, unit.order) for unit in after.units]:
        raise PatchError("invalid_outputs")
    edits = {new.key: new.source for old, new in zip(before.units, after.units, strict=True)
             if old.source != new.source}
    if not edits:
        raise PatchError("invalid_outputs")
    return codec.render(before, edits, codec.config)


def archive_change(original, target, path, checkpoint, *, story=STORY, font=FONT, font_member=FONT_MEMBER, story_dialect='stsc4'):
    from plugins.vn_filename_texture.archive import CONFIG, FilenameArchiveCodec
    from plugins.vn_filename_texture.stsc import Stsc4, Stsc7
    from plugins.vn_psychedelica_locale_font.locale_font import CjkFontAtlas, CONFIG as FONT_CONFIG

    before, after = BytesIO(original), BytesIO(target)
    archive = FilenameArchiveCodec()
    old_index, new_index = archive.inspect(before, CONFIG), archive.inspect(after, CONFIG)
    if [(member.key, member.name) for member in old_index.members] != [
            (member.key, member.name) for member in new_index.members]:
        raise PatchError("invalid_outputs")
    replacements = {}
    text = {"stsc4": Stsc4, "stsc7": Stsc7}[story_dialect]() if path == story else None
    atlas = CjkFontAtlas() if path == font else None
    for old, new in zip(old_index.members, new_index.members, strict=True):
        checkpoint()
        old_stream, new_stream = BytesIO(), BytesIO()
        archive.read_member(before, old_index, old.key, old_stream, CONFIG)
        archive.read_member(after, new_index, new.key, new_stream, CONFIG)
        stock, edited = old_stream.getvalue(), new_stream.getvalue()
        if stock == edited:
            continue
        if path == story and old.name.endswith(".bin"):
            result = story_change(stock, edited, text)
        elif path == font and old.name == font_member:
            result = texture_change(stock, edited, atlas, FONT_CONFIG)
        else:
            raise PatchError("invalid_outputs")
        if result != edited:
            raise PatchError("invalid_outputs")
        replacements[old.key] = BytesIO(edited)
    if not replacements:
        raise PatchError("invalid_outputs")
    output = BytesIO()
    archive.rebuild(before, old_index, replacements, output, CONFIG)
    return output.getvalue()


def require_canonical(path, original, target, checkpoint, *, graphic=GRAPHIC, story=STORY,
                      font=FONT, font_member=FONT_MEMBER, story_dialect='stsc4'):
    from scriptneko.sdk import FormatError, GameAssetError

    try:
        if path == graphic:
            from plugins.vn_filename_texture.texture import CONFIG, TextureImageCodec
            canonical = texture_change(original, target, TextureImageCodec(), CONFIG)
        else:
            canonical = archive_change(original, target, path, checkpoint, story=story, font=font,
                                       font_member=font_member, story_dialect=story_dialect)
    except (FormatError, GameAssetError) as error:
        raise PatchError("invalid_outputs") from error
    if canonical != target:
        raise PatchError("invalid_outputs")


def unchanged_blocks(original, target):
    matches = []
    for offset in range(0, min(len(original), len(target)), BLOCK):
        stop = min(offset + BLOCK, len(original), len(target))
        if original[offset:stop] != target[offset:stop]:
            continue
        if matches and matches[-1][1] + matches[-1][2] == offset:
            stock, revised, size = matches.pop()
            matches.append((stock, revised, size + stop - offset))
        else:
            matches.append((offset, offset, stop - offset))
    if not matches and original[:1] == target[:1]:
        matches.append((0, 0, 1))
    return matches


def write(item, original, target, output, checkpoint, *, stock=STOCK, output_limits=OUTPUT_LIMITS,
          graphic=GRAPHIC, story=STORY, font=FONT, font_member=FONT_MEMBER, story_dialect='stsc4'):
    name = item["name"]
    if (name not in output_limits or item["path"] != name or pin(item["original"]) != stock[name]
            or not 2 * BLOCK <= item["output"]["size"] <= output_limits[name]):
        raise PatchError("invalid_outputs")
    original.seek(0)
    target.seek(0)
    before = original.read(item["original"]["size"] + 1)
    after = target.read(output_limits[name] + 1)
    if (len(before), sha256(before).hexdigest()) != stock[name]:
        raise PatchError("source_changed")
    if (len(after), sha256(after).hexdigest()) != pin(item["output"]):
        raise PatchError("output_changed")
    require_canonical(name, before, after, checkpoint, graphic=graphic, story=story, font=font,
                                       font_member=font_member, story_dialect=story_dialect)
    result = encode(original, target, output, len(before), len(after), unchanged_blocks(before, after), checkpoint)
    if (result["literal_bytes"] or result["original_sha256"] != item["original"]["sha256"]
            or result["output_sha256"] != item["output"]["sha256"]):
        raise PatchError("output_changed")
    return result
