# SPDX-License-Identifier: GPL-3.0-only
"""Plain RPG Maker MV/MZ event lists and artwork, using the existing MV codec.

The only speaker evidence this codec reads is a literal preceding NameBoxSet.
MZ-specific header names, actor IDs and portraits do not imply a speaker.
No runtime, plug-in or System.json content is loaded.
"""
import json
import re

from .model import Binding, Container

ENGINE = "RPG Maker MV/MZ"
PLUGIN_IDS = ("vn_yttd_mv",)
WARNING = "Plain map and common event messages and PNGs only. MZ name fields are not imported as speakers."
_ROOTS = ("", "www/")
_MARKERS = ("data/system.json", "data/mapinfos.json", "data/commonevents.json")
_CORES = ("js/rpg_core.js", "js/rmmz_core.js")
_EVENT = re.compile(r"data/(?:map(?!000)[0-9]{3}|commonevents)\.json")
_ART = re.compile(
    r"(?:img/(?:animations|battlebacks[12]|characters|enemies|faces|parallaxes|pictures|"
    r"sv_actors|sv_enemies|system|tilesets|titles[12])/(?:[^/]+/)*[^/]+\.png|icon/icon\.png)"
)
_PNG = b"\x89PNG\r\n\x1a\n"
_LIMIT = 16 * 1024**2


def _relative(path):
    return path.casefold().removeprefix("www/")


def _roots(paths):
    return [r for r in _ROOTS if all(r + name in paths for name in _MARKERS)
            for core in _CORES if r + core in paths]


def matches(paths):
    # Keep mixed/multi-root layouts out of a generic format fallback. A
    # candidate can only be produced for one unambiguous runtime.
    return bool(_roots(paths))


def interested(path):
    local = _relative(path)
    return bool(_EVENT.fullmatch(local) or _ART.fullmatch(local))


def layout_marker(path):
    return _relative(path) in _MARKERS + _CORES or interested(path)


def candidates(path, header, paths):
    roots = _roots(paths)
    if len(roots) != 1 or not interested(path) or path.casefold() != roots[0] + _relative(path):
        return ()
    if _EVENT.fullmatch(_relative(path)):
        prefix = b"[" if _relative(path) == "data/commonevents.json" else b"{"
        if not header.lstrip().startswith(prefix) or b"\0" in header:
            return ()
    elif not header.startswith(_PNG):
        return ()
    return (Container("vn_yttd_mv:loose", {"member_name": path}),)


def member_candidate(path, member):
    return path == member and interested(path)


def dialogue(path, member):
    return path == member and bool(_EVENT.fullmatch(_relative(path)))


def _commands(commands):
    if not isinstance(commands, list):
        return False
    for cmd in commands:
        if (not isinstance(cmd, dict) or type(cmd.get("code")) is not int
                or type(cmd.get("indent")) is not int or cmd["indent"] < 0
                or not isinstance(cmd.get("parameters"), list)):
            return False
        args = cmd["parameters"]
        if cmd["code"] == 101 and (len(args) not in (4, 5) or type(args[0]) is not str
                                   or any(type(a) is not int for a in args[1:4])
                                   or (len(args) == 5 and type(args[4]) is not str)):
            return False
        if cmd["code"] == 356 and (len(args) != 1 or type(args[0]) is not str):
            return False
    return True


def _events(path, data):
    if not 0 < len(data) <= _LIMIT:
        return False
    try:
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return False
    common = _relative(path) == "data/commonevents.json"
    rows = obj if common else obj.get("events") if isinstance(obj, dict) else None
    if not isinstance(rows, list) or not rows or rows[0] is not None:
        return False
    for idx, row in enumerate(rows):
        if row is None:
            continue
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] != idx:
            return False
        pages = [row] if common else row.get("pages")
        if not isinstance(pages, list) or not all(
            isinstance(page, dict) and _commands(page.get("list")) for page in pages
        ):
            return False
    return True


def binding(path, member, data, names):
    if not member_candidate(path, member):
        return None
    if dialogue(path, member):
        # The native parser additionally checks duplicate JSON fields, choice
        # mirrors, message continuation ownership and exact byte spans.
        if _events(path, data):
            return Binding("dialogue", "vn_yttd_mv:events", {"variant": "yttd-ja-v1"})
    elif data.startswith(_PNG):
        return Binding("image", "vn_yttd_mv:png", {"format": "png"})
    return None
