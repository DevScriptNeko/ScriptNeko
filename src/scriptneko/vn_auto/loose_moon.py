# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary mkxp lang.dat ZIPs. Never inspect a game's RGSSAD or run Ruby.

The archive holds independent translations. Bind just the requested source
slot, leaving the other languages and non-event data intact.
"""
from scriptneko.game_assets.contracts import GameAssetError

from .model import Binding, Container

ENGINE = "RPG Maker XP (lang.dat)"
PLUGIN_IDS = ("vn_moon_locale",)
NEEDS_SOURCE = True
WARNING = "Selected language slot only. Some native fields accept ASCII characters only."
_SLOTS = ("de", "zh-CN", "es", "sk", "ko", "ru", "pt-BR", "pl", "it", "fr", "tr")
_DIALOGUE = {f"lang/{slot}/lang.rxdata": slot for slot in _SLOTS}
_MENU = {f"lang/{slot}/meta.rxdata": slot for slot in _SLOTS}
_MARKERS = ("game.ini", "mkxp.conf")


def interested(path):
    return path.casefold().rsplit("/", 1)[-1] == "lang.dat"


def layout_marker(path):
    return interested(path) or path.casefold().rsplit("/", 1)[-1] in _MARKERS


def matches(paths):
    archives = [key for key in paths if interested(key)]
    if len(archives) != 1 or archives[0].count("/") > 1:
        return False
    directory = archives[0][:-len("lang.dat")]
    return all(directory + name in paths for name in _MARKERS)


def candidates(path, header, paths, *, source_locale):
    if (not interested(path) or not matches(paths)
            or not header.startswith(b"PK\x03\x04")):
        return ()
    return (Container("vn_moon_locale:language-zip", {"variant": "moon-lang-zip-v1"}),)


def dialogue(path, member):
    return member in _DIALOGUE


def available_slots(index):
    names = {m.name for m in index.members if m.size}
    if 'lang/index.rxdata' not in names:
        return set()
    return {slot for name, slot in _DIALOGUE.items()
            if name in names and f'lang/{slot}/meta.rxdata' in names}


def member_candidate(path, member):
    if dialogue(path, member) or member in _MENU:
        return True
    parts = member.split("/", 3)
    return (len(parts) == 4 and parts[0] == "lang" and parts[1] in _SLOTS
            and parts[2] == "Graphics" and parts[3].casefold().endswith(".png"))


def selected_member(path, member, *, source_locale):
    return source_locale in _SLOTS and member.startswith(f"lang/{source_locale}/")


def binding(path, member, data, names, *, source_locale):
    if not member_candidate(path, member) or not selected_member(path, member, source_locale=source_locale):
        return None
    base = f"lang/{source_locale.casefold()}/"
    if not {"lang/index.rxdata", base + "lang.rxdata", base + "meta.rxdata"} <= names:
        return None
    if dialogue(path, member):
        if not data.startswith(b"\x04\x08{") or b"map_data_ary" not in data or b"ce_data_ary" not in data:
            return None
        # The basic event reader cannot preserve every control operand.
        # Require the stricter path and controls signature for tagged files.
        if b"\\" in data:
            return Binding("dialogue", "vn_moon_locale:story-protected-tags",
                           {"variant": "moon-story-protected-tags-v1", "slot": source_locale})
        return Binding("dialogue", "vn_moon_locale:dialogue", {"variant": "moon-locale-events-v1"})
    if member in _MENU:
        if data.startswith(b"\x04\x08{") and b"menu_bio" in data and b"scene_save_title" in data:
            return Binding("dialogue", "vn_moon_locale:menu-bios", {"variant": "moon-menu-bios-v1"})
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Binding("image", "vn_moon_locale:png", {"format": "png"})
    return None


def qualified(accepted):
    # A translated menu alone says nothing about coverage of story dialogue.
    return any(name in _DIALOGUE for name in accepted)


def source_locales(sources):
    rules = [rule for source in sources for rule in source.rules if rule.kind == "dialogue"]
    stories = [rule for rule in rules if rule.pattern in _DIALOGUE]
    if len(sources) == len(stories) == 1 and len(rules) in (1, 2):
        story, = stories
        slot = _DIALOGUE[story.pattern]
        if (story.codec.codec_id in ("vn_moon_locale:dialogue", "vn_moon_locale:story-protected-tags")
                and story.codec.config.get("slot", slot) == slot
                and all(rule is story or (_MENU.get(rule.pattern) == slot
                                          and rule.codec.codec_id == "vn_moon_locale:menu-bios")
                        for rule in rules)):
            return (slot,)
    raise GameAssetError("lineage", "Expected one language archive and one matching event table")
