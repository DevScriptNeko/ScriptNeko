"""Native If Found actor facts from immutable Unity scene inputs.

SPDX-License-Identifier: GPL-3.0-only
"""

from collections import defaultdict
from struct import unpack_from, calcsize
from scriptneko.sdk import GameAssetError
from .serialized import SerializedArchiveCodec, VARIANT

VERSION = "2019.3.13f1"
CONFIG = {"variant": VARIANT, "unity_version": VERSION}
SCRIPT_IDS = {140: "Character", 162: "LocaData", 884: "LocalisationText", 909: "Say"}


class Fields:
    def __init__(self, raw):
        self.raw, self.pos = raw, 28

    def number(self, code):
        size = calcsize("<" + code)
        if self.pos + size > len(self.raw):
            raise ValueError("native field extent")
        out = unpack_from("<" + code, self.raw, self.pos)[0]
        self.pos += size
        return out

    def text(self):
        size = self.number("I")
        if size > 65536 or self.pos + size > len(self.raw):
            raise ValueError("native string extent")
        text = self.raw[self.pos : self.pos + size].decode("utf8", "strict")
        self.pos = (self.pos + size + 3) & ~3
        if self.pos > len(self.raw):
            raise ValueError("native string alignment")
        return text

    def pointer(self):
        return self.number("i"), self.number("q")

    def boolean(self):
        if self.number("B") not in (0, 1):
            raise ValueError("native boolean")
        self.pos = (self.pos + 3) & ~3

    def done(self):
        if self.pos != len(self.raw):
            raise ValueError("native trailing fields")


def say(raw):
    r = Fields(raw)
    r.text()
    r.number("i")
    r.text()
    r.number("i")
    r.text()
    r.text()
    actor = r.pointer()
    r.pointer()
    r.pointer()
    r.boolean()
    r.number("i")
    r.boolean()
    r.boolean()
    r.boolean()
    r.pointer()
    r.done()
    return actor


def localised(raw):
    r = Fields(raw)
    r.text()
    r.number("q")
    target = r.pointer()
    index = r.number("i")
    r.done()
    return target, index


def character(raw):
    # Only the explicitly declared leading nameText field is read. The remaining
    # portrait and presentation fields stay opaque because they are not rewritten.
    r = Fields(raw)
    r.text()
    name = r.text()
    if len(name) > 128 or not name.isprintable():
        raise ValueError("native character name")
    return name.strip()


def scene_links(stream, check=lambda: None):
    codec = SerializedArchiveCodec()
    index = codec.inspect(stream, CONFIG)
    names = {}
    lines = {}
    local = []
    for member in index.members:
        if member.state.class_id != 114:
            continue
        at = index.state.data_offset + member.state.relative_offset
        prefix = codec.read(stream, at, min(member.size, 28))
        if len(prefix) < 28:
            continue
        file, script = unpack_from("<iq", prefix, 16)
        if file != 1 or script not in (140, 884, 909):
            continue
        if member.size > 1024**2:
            raise ValueError("native speaker record budget")
        check()
        raw = codec.read(stream, at, member.size)
        if script == 140:
            names[member.state.path_id] = character(raw)
        elif script == 909:
            lines[member.state.path_id] = say(raw)
        else:
            local.append(localised(raw))
    links = defaultdict(set)
    for (file, target), row in local:
        if file != 0 or target not in lines or row < 0:
            continue
        afile, actor = lines[target]
        if afile == 0 and actor in names and names[actor]:
            links[row].add(names[actor])
    return links


def verify_scripts(stream):
    codec = SerializedArchiveCodec()
    index = codec.inspect(stream, CONFIG)
    names = {}
    for member in index.members:
        if member.state.class_id != 115 or member.state.path_id not in SCRIPT_IDS:
            continue
        at = index.state.data_offset + member.state.relative_offset
        raw = codec.read(stream, at, min(member.size, 256))
        if len(raw) < 4:
            raise ValueError("native MonoScript extent")
        size = unpack_from("<I", raw)[0]
        if not 0 < size <= min(128, len(raw) - 4):
            raise ValueError("native MonoScript name")
        names[member.state.path_id] = raw[4 : 4 + size].decode("utf8")
    if names != SCRIPT_IDS:
        raise ValueError("native MonoScript binding changed")
