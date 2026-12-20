# SPDX-License-Identifier: GPL-3.0-only
"""Fixed native TGA slots, common icons and ICNS PNG representations."""

from collections.abc import Mapping
from io import BytesIO
from struct import unpack_from
from scriptneko.sdk import (
    GameAssetError,
    ImageDocument,
    ImageFrame,
    decode_png_rgba,
    encode_rgba_png,
)
from plugins.vn_agar import (
    pak_frames as common,
    dr2_tga as tga,
    direct_icons as ico,
    direct_icns as icns,
)
from plugins.vn_agar.pak import DanganPakCodec

PACK = {"variant": "dr1-nested-tga-fixed-v1"}
FAMILY = {"variant": "dr1-icns-png-v1"}
INDEX8 = {(432, 64), (106, 52), (22, 22)}
TARGETS = {
    key.replace("Dr2", "Dr1").replace("DR2", "DR1"): key
    for key in (*ico.PNG_MEMBERS, ico.ICO_MEMBER)
}


def require(ok):
    if not ok:
        raise GameAssetError("layout", "Unexpected DR1 image or changed layout")


def slot(raw):
    # Some 24-bit palette tables declare attribute depth eight despite 8-bit
    # indices. Normalize for pixel access only. Retain the native descriptor.
    special = raw[17] == 8 and raw[:3] == b"\0\1\1"
    if special:
        require(unpack_from("<HH", raw, 12) in INDEX8 and raw[7] == 24 and raw[16] == 8)
        raw = raw[:17] + b"\0" + raw[18:]
    data, pad = common.split_alignment(raw)
    return data, pad, special


def locate(raw):
    require(type(raw) is bytes and 8 <= len(raw) <= common.MAX_PACKAGE_BYTES)
    package = DanganPakCodec()
    result = {}
    pixels = 0
    visited = 0

    def visit(buf, at, prefix):
        nonlocal pixels, visited
        try:
            index = package.inspect(BytesIO(buf), common.PAK_CONFIG)
        except GameAssetError:
            if prefix:
                return
            raise
        visited += len(index.members)
        require(visited <= 65536)
        for m in index.members:
            a = m.state.offset
            piece = buf[a : a + m.size]
            key = prefix + m.key
            if piece[:3] in (b"\0\1\1", b"\0\0\2") and len(piece) >= 18:
                body, _, _ = slot(piece)
                native = tga.layout(body)
                pixels += native.width * native.height
                require(
                    pixels <= common.MAX_DOCUMENT_PIXELS
                    and len(result) < common.MAX_SLOTS
                )
                result[key] = (at + a, m.size)
            elif not prefix and len(piece) >= 8:
                n, first = unpack_from("<II", piece)
                if 1 <= n <= 4096 and 8 <= first <= len(piece):
                    visit(piece, at + a, key + "-")

    visit(raw, 0, "")
    return result


class PakImages:
    api_version = 1
    codec_id = "vn_agar_dr1:pak-images"
    version = "1.0.0"
    can_write = True
    parallel_decode = True

    def validate_config(self, cfg):
        require(isinstance(cfg, Mapping) and dict(cfg) == PACK)

    def decode(self, raw, cfg):
        self.validate_config(cfg)
        frames = []
        decoder = tga.Danganronpa2Tga()
        for key, (a, n) in locate(raw).items():
            data, _, _ = slot(raw[a : a + n])
            (frame,) = decoder.decode(data, tga.CONFIG).frames
            frames.append(ImageFrame(key, frame.png, frame.width, frame.height))
        require(frames)
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, cfg):
        self.validate_config(cfg)
        require(
            type(document) is ImageDocument
            and document.codec_id == self.codec_id
            and isinstance(replacements, Mapping)
        )
        entries = locate(document.raw)
        require(
            entries
            and tuple(entries) == tuple(f.frame_id for f in document.frames)
            and replacements.keys() <= entries.keys()
        )
        if not replacements:
            return document.raw
        output = bytearray(document.raw)
        decoder = tga.Danganronpa2Tga()
        for key, png in replacements.items():
            a, n = entries[key]
            data, pad, special = slot(document.raw[a : a + n])
            native = decoder.decode(data, tga.CONFIG)
            body = decoder.encode(native, {"image": png}, tga.CONFIG)
            if special:
                body = body[:17] + b"\x08" + body[18:]
            require(len(body) + len(pad) == n)
            output[a : a + n] = body + pad
        result = bytes(output)
        require(locate(result) == entries)
        return result


class Icons(ico.Danganronpa2DirectIcons):
    codec_id = "vn_agar_dr1:icons"

    @staticmethod
    def validate_config(config):
        require(
            isinstance(config, Mapping)
            and set(config) == {"member"}
            and type(config["member"]) is str
            and config["member"] in TARGETS
        )

    def decode(self, raw, config):
        self.validate_config(config)
        before = ico.Danganronpa2DirectIcons().decode(
            raw, {"member": TARGETS[config["member"]]}
        )
        return ImageDocument(self.codec_id, raw, before.frames, state=before)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(
            type(document) is ImageDocument
            and document.codec_id == self.codec_id
            and type(document.state) is ImageDocument
            and document.raw == document.state.raw
            and document.frames == document.state.frames
        )
        return ico.Danganronpa2DirectIcons().encode(
            document.state, replacements, {"member": TARGETS[config["member"]]}
        )


def family(raw):
    require(
        type(raw) is bytes
        and 8 <= len(raw) <= 8 * 1024**2
        and icns.HEADER.unpack_from(raw) == (b"icns", len(raw))
    )
    out = {}
    pos = 8
    for tag in icns.ORDER:
        require(pos + 8 <= len(raw))
        actual, size = icns.HEADER.unpack_from(raw, pos)
        require(tag == actual and 8 < size <= len(raw) - pos)
        buf = raw[pos + 8 : pos + size]
        if tag in icns.PNG_SHAPES:
            ico.png_parts(buf, icns.PNG_SHAPES[tag])
        else:
            require(
                {b"il32": 1461, b"is32": 545, b"l8mk": 1032, b"s8mk": 264}[tag] == size
            )
        out[tag] = buf
        pos += size
    require(pos == len(raw))
    return out


class Family(PakImages):
    codec_id = "vn_agar_dr1:icns"

    def validate_config(self, cfg):
        require(isinstance(cfg, Mapping) and dict(cfg) == FAMILY)

    def decode(self, raw, cfg):
        self.validate_config(cfg)
        blocks = family(raw)
        frames = []
        for tag, shape in icns.PNG_SHAPES.items():
            w, h = shape[:2]
            png = encode_rgba_png(w, h, ico.png_pixels(blocks[tag], shape))
            frames.append(ImageFrame(tag.decode(), png, w, h))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, cfg):
        self.validate_config(cfg)
        require(
            type(document) is ImageDocument
            and document.codec_id == self.codec_id
            and isinstance(replacements, Mapping)
        )
        require(replacements.keys() <= {tag.decode() for tag in icns.PNG_SHAPES})
        entries = []
        for tag, data in family(document.raw).items():
            key = tag.decode()
            if key in replacements:
                shape = icns.PNG_SHAPES[tag]
                w, h, rgba = decode_png_rgba(replacements[key])
                require((w, h) == shape[:2])
                data = ico.png_replace(data, shape, ico.png_pixels(data, shape), rgba)
            entries.append(icns.HEADER.pack(tag, len(data) + 8) + data)
        buf = b"".join(entries)
        result = icns.HEADER.pack(b"icns", len(buf) + 8) + buf
        family(result)
        return result
