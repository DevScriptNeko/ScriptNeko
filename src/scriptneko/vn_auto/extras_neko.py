# SPDX-License-Identifier: GPL-3.0-only
"""NekoNovel plain UTF-8 scripts. Resolve display tags from the same package.

The only supported name declarations are two closed, straight-line idioms.
No general script evaluation or fall-through between bookmarks is allowed.
"""
from codecs import BOM_UTF8
from io import BytesIO
import re

from .model import Binding, Container

ENGINE = "NekoNovel"
PLUGIN_IDS = ("vn_nknoevl", "vn_nknoevl_extra")
WARNING = ("Only literal messages, selected UI strings, PNGs and cursors. "
           "Speakers use the native IDs in the name script. JPEG promotion requires a verified loader.")
_SCRIPTS = "scripts.nkpack"
_IMAGES = "images.nkpack"
_TABLE = "Scripts/이름.txt"
_HEADER = b"\x0f\0\0\0NKNOEVL PACKAGE"
_BOOKMARK = re.compile(r"북마크[ \t]+([^ \t]+)")
_LABEL = re.compile(r"[가-힣]{1,24}[0-9]{0,3}")
_ASSIGN = re.compile(r'변수 캐릭명 = "([a-z][a-z0-9_-]{0,47})"')
_INSTANT = ("변수트리거 캐릭명 이름.txt 변수트리거", "변수 이름_1 = 0")
_FADE = ("변수 이름_1 = 1", "쓰레드 캐릭명페이드아웃", "페이드아웃 name_{{캐릭명}} 300",
         "쓰레드", "쓰레드시작")
_LINE = re.compile(rb"(?m)^[ \t]*" + "대사".encode() + rb"(?:" + "잇기".encode() + rb")?[ \t]+")
_BOX = re.compile(rb"(?m)^" + "메세지박스".encode() + rb"[ \t]+([^\r\n]+)")
_PAGE = re.compile(rb"(?m)^" + "라벨 페이지번호 938 658 255 255 255 255 ".encode() + rb"([^\r\n]+)")


def interested(path):
    return path.casefold() in (_SCRIPTS, _IMAGES)


def layout_marker(path):
    return path.casefold().endswith(".nkpack")


def matches(paths):
    return _SCRIPTS in paths


def candidates(path, header, paths):
    if not interested(path) or not header.startswith(_HEADER):
        return ()
    return (Container("vn_nknoevl:nkpack", {"variant": "nknoevl-zlib-utf8-backslash-v1"}),)


def _actors(raw):
    if not raw.startswith(BOM_UTF8) or len(raw) > 128 * 1024:
        return {}
    try:
        lines = raw[3:].decode("utf-8").split("\r\n")
    except UnicodeError:
        return {}
    blocks, label = {}, None
    for line in lines:
        if len(line) > 8192 or any(c in line for c in "\0\r\n"):
            return {}
        line = line.strip(" \t")
        if not line or line.startswith("//"):
            continue
        if mark := _BOOKMARK.fullmatch(line):
            label = mark[1]
            if label in blocks:
                return {}
            blocks[label] = []
        elif label is not None:
            blocks[label].append(line)

    actors = {}
    for label, block in blocks.items():
        if not _LABEL.fullmatch(label):
            continue
        if len(block) == 4 and tuple(block[:2]) == _INSTANT and block[-1] == "점프 종료":
            match = _ASSIGN.fullmatch(block[2])
        elif len(block) == 8 and tuple(block[:5]) == _FADE and block[-2:] == ["딜레이 300", "점프 종료"]:
            match = _ASSIGN.fullmatch(block[5])
        else:
            continue
        if match and match[1] != "default":
            actors[label] = match[1]
    return actors if len(actors) <= 128 else {}


def options_for_index(path, index, spec, assets, stream, options):
    if path.casefold() != _SCRIPTS:
        return options
    tables = [m for m in index.members if m.name == _TABLE]
    actors = {}
    if len(tables) == 1 and 3 < tables[0].size <= 128 * 1024:
        data = BytesIO()
        assets.read_member(spec.codec_id, stream, index, tables[0].key, data, spec.config)
        actors = _actors(data.getvalue())
    return dict(options, actors=actors)


def dialogue(path, member):
    return (path.casefold() == _SCRIPTS and member.startswith("Scripts/") and member != _TABLE
            and member.endswith(".txt"))


def member_candidate(path, member):
    return dialogue(path, member) or (path.casefold() == _IMAGES and member.startswith("Images/")
                                      and member.casefold().endswith((".png", ".cur")))


def qualified(accepted):
    return any(kind == "image" or ref.codec_id == "vn_nknoevl:dialogue" for kind, ref in accepted.values())


def _literal(rows):
    return rows and all(all(tag not in row for tag in (b"{{", b"}}", b"//")) for row in rows)


def binding(path, member, data, names, *, actors=None):
    if not member_candidate(path, member):
        return None
    if dialogue(path, member):
        if not actors or not data.startswith(BOM_UTF8) or len(data) > 4 * 1024**2:
            return None
        body = data[3:]
        if _LINE.search(body):
            return Binding("dialogue", "vn_nknoevl:dialogue",
                           {"variant": "nekonovel-utf8-crlf-name-script-v1", "actors": actors})
        if _literal(_BOX.findall(body)):
            return Binding("dialogue", "vn_nknoevl_extra:message-box",
                           {"variant": "nekonovel-message-box-argument-v1"})
        if _literal(_PAGE.findall(body)):
            return Binding("dialogue", "vn_nknoevl_extra:gallery-page-label",
                           {"variant": "nekonovel-gallery-page-label-v1"})
    elif member.casefold().endswith(".png") and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Binding("image", "vn_nknoevl:raster", {"format": "png"})
    elif member.casefold().endswith(".cur") and data.startswith(b"\0\0\2\0\1\0\x20\x20\0\0"):
        return Binding("image", "vn_nknoevl_extra:cursor", {"variant": "cur-one-32x32-bgra-dib-v1"})
    return None
