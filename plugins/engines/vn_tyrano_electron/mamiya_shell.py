# SPDX-License-Identifier: GPL-3.0-only
"""Five editable resource views in the exact MAMIYA Windows launcher."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import struct
from zlib import crc32

from PIL import Image

from scriptneko.sdk import (
    ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame,
    decode_png_rgba, encode_rgba_png,
)
from .archive import alias

ARCHIVE = "vn_tyrano_electron:mamiya-windows-shell"
RASTER = "vn_tyrano_electron:mamiya-windows-icon"
VARIANT = "mamiya-steam-1394930-windows-group1-v1"
STOCK = "2efc00e050ec9deedec601244bda96d0038f6ddf2a1f26b3fc834e7573d5322b"
SIZE = 104615424
SLOTS = (
    (16, 103794624, 1128),
    (24, 103795752, 2440),
    (32, 103798192, 4264),
    (48, 103802456, 9640),
    (256, 103812096, 48217),
)
PNG = bytes.fromhex("89504e470d0a1a0a")
OUTSIDE_ICONS = "0893ae17d7fec0b6a321d400779738c01464a683db9111e5a77e534c881f4792"
ORIGINAL_PNG = "ba024663a76d9b7acc9970c5052891210a905cb88cc2791d4994891999245969"
FIXED_IMAGE_DATA = {
    16: "8aa906e2464306d57d53a539c47bf4e0bd18e41891441919febbe672130b612d",
    24: "5b784cec540eadfbffbcf22b6d2d3da97d7adb7b7382dba7f173b1b2928523f4",
    32: "7bc3bc45fe23b04dcb75f8d4c79c786d084687792120ab6dd172c3ea005372ed",
    48: "81e142cef1951eee063951c709420bd7a84b7ca5c05fe62458238fa4733e701d",
    256: "90ab1fdbac78c69e8aace41655d80ceffac27f5b841e7a52dd77bc37882aff43",
}


def fail(code, message):
    raise GameAssetError(code, message)


def exact_config(config):
    if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
        fail("config", "Expected the exact MAMIYA Windows icon variant")


def png_chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc32(kind + body))


def payload_pixels(raw):
    if raw[:8] == PNG and len(raw) == SLOTS[-1][2]:
        width, height, rgba = decode_png_rgba(raw)
        if (width, height) != (256, 256):
            fail("geometry", "Expected the exact 256-pixel launcher icon")
        return 256, rgba
    dimension = next((side for side, _, size in SLOTS[:-1] if size == len(raw)), None)
    if dimension is None or struct.unpack_from("<IiiHHI", raw) != (40, dimension, dimension * 2, 1, 32, 0):
        fail("geometry", "Expected a qualified MAMIYA launcher DIB")
    rgba = Image.frombytes("RGBA", (dimension, dimension), raw[40:40 + dimension**2 * 4], "raw", "BGRA", 0, -1).tobytes()
    return dimension, rgba


def native_png(raw, side, pixels):
    sink = BytesIO()
    Image.frombytes("RGBA", (side, side), pixels).save(sink, "PNG", optimize=True)
    candidate = sink.getvalue()
    end = png_chunk(b"IEND", b"")
    if candidate[:33] != raw[:33] or not candidate.endswith(end):
        fail("geometry", "MAMIYA PNG wrapper differs")
    spare = len(raw) - len(candidate)
    if spare == 0:
        return candidate
    if spare >= 12:
        return candidate[:-len(end)] + png_chunk(b"snPd", bytes(spare - 12)) + end
    fail("geometry", "MAMIYA PNG cannot fit its original icon slot")


def validate_result_payload(side, raw):
    width, rgba = payload_pixels(raw)
    if width != side:
        fail("geometry", "MAMIYA launcher icon belongs to a different slot")
    if side == 256:
        native = raw if sha256(raw).hexdigest() == ORIGINAL_PNG else native_png(raw, side, rgba)
        if native != raw:
            fail("image", "MAMIYA launcher PNG result is not canonical")
        structure = raw[:33] + raw[-12:]
    else:
        structure = raw[:40] + raw[40 + side**2 * 4:]
    fixed = bytearray(rgba)
    for i in range(0, len(fixed), 4):
        if fixed[i + 3]:
            fixed[i:i + 3] = bytes(3)
    if sha256(structure + fixed).hexdigest() != FIXED_IMAGE_DATA[side]:
        fail("image", "MAMIYA launcher mask, transparent pixels, or native metadata differ")


class MamiyaIconImage:
    codec_id = RASTER
    version = "1.0.0"
    api_version = 1
    can_write = True

    validate_config = staticmethod(exact_config)

    @staticmethod
    def decode(raw, config):
        exact_config(config)
        if type(raw) is not bytes:
            fail("image", "MAMIYA icon payload must be immutable")
        side, rgba = payload_pixels(raw)
        frame = ImageFrame("frame", encode_rgba_png(side, side, rgba), side, side)
        return ImageDocument(RASTER, raw, (frame,), (side, rgba))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail("contract", "Expected an original MAMIYA icon snapshot")
        original = self.decode(document.raw, config)
        if document != original or set(replacements) - {"frame"}:
            fail("snapshot", "MAMIYA icon snapshot differs")
        if "frame" not in replacements:
            return original.raw
        side, stock = original.state
        width, height, pixels = decode_png_rgba(replacements["frame"])
        if (width, height) != (side, side) or stock[3::4] != pixels[3::4]:
            fail("geometry", "MAMIYA icon geometry and alpha must remain fixed")
        if any(stock[i:i + 3] != pixels[i:i + 3] for i in range(0, len(stock), 4) if not stock[i + 3]):
            fail("image", "Fully transparent MAMIYA icon RGB must remain fixed")
        if stock == pixels:
            return original.raw
        if side == 256:
            native = native_png(original.raw, side, pixels)
        else:
            bgra = Image.frombytes("RGBA", (side, side), pixels).tobytes("raw", "BGRA")
            stride = side * 4
            bottom_up = b"".join(bgra[y:y + stride] for y in range(len(bgra) - stride, -1, -stride))
            native = original.raw[:40] + bottom_up + original.raw[40 + len(bottom_up):]
        if self.decode(native, config).state != (side, pixels):
            fail("verify", "Fresh MAMIYA icon pixels differ")
        return native


def members():
    return tuple(ArchiveMember(f"icon-{side}", f"launcher/{side}.icon", size, (offset, size)) for side, offset, size in SLOTS)


class MamiyaLauncherArchive:
    codec_id = ARCHIVE
    version = "1.0.0"
    api_version = 1
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def blocks(self, source, remaining):
        while remaining:
            if self.cancellation is not None:
                self.cancellation.check()
            block = source.read(min(1024**2, remaining))
            if not block or len(block) > remaining:
                fail("source", "MAMIYA launcher bytes changed during transfer")
            remaining -= len(block)
            yield block

    def check(self, source, config):
        exact_config(config)
        if source.seek(0, 2) != SIZE:
            fail("source", "MAMIYA launcher length differs")
        source.seek(0)
        full, outside = sha256(), sha256()
        selected = {}
        for side, offset, size in SLOTS:
            for block in self.blocks(source, offset - source.tell()):
                full.update(block)
                outside.update(block)
            raw = b"".join(self.blocks(source, size))
            full.update(raw)
            selected[side] = raw
        for block in self.blocks(source, SIZE - source.tell()):
            full.update(block)
            outside.update(block)
        if source.read(1) or outside.hexdigest() != OUTSIDE_ICONS:
            fail("source", "MAMIYA launcher fingerprint differs")
        digest = full.hexdigest()
        if digest != STOCK:
            for side, raw in selected.items():
                validate_result_payload(side, raw)
        return digest

    def inspect(self, source, config):
        digest = self.check(source, config)
        return ArchiveIndex(ARCHIVE, members(), digest)

    def check_index(self, source, index, config, *, stock_only=False):
        digest = self.check(source, config)
        known = members()
        if type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or index.members != known or index.state != digest:
            fail("index", "MAMIYA icon index differs from the fixed resource directory")
        if stock_only and digest != STOCK:
            fail("source", "MAMIYA launcher requires the original stock build for edits")
        return {member.key: member for member in known}

    def read_raw(self, source, output, member, offset):
        if alias(source, output) or output.seek(0, 2):
            fail("stream", "MAMIYA icon needs a separate empty destination")
        size = member.size
        source.seek(offset)
        for block in self.blocks(source, size):
            output.write(block)

    def read_member(self, source, index, member_key, output, config):
        known = self.check_index(source, index, config)
        if type(member_key) is not str or member_key not in known:
            fail("stream", "Unknown MAMIYA icon member")
        member = known[member_key]
        self.read_raw(source, output, member, member.state[0])
        self.check_index(source, index, config)

    def read_members(self, source, index, member_keys, open_output, config):
        known = self.check_index(source, index, config)
        if type(member_keys) not in (tuple, list) or len(member_keys) > len(known) or not callable(open_output):
            fail("stream", "MAMIYA icon batch request differs")
        keys = tuple(member_keys)
        if any(type(key) is not str for key in keys) or len(keys) != len(set(keys)):
            fail("stream", "MAMIYA icon batch keys must be unique")
        if set(keys) - known.keys():
            fail("stream", "MAMIYA icon batch contains an unknown key")
        for key in keys:
            member = known[key]
            with open_output(key) as output:
                self.read_raw(source, output, member, member.state[0])
        self.check_index(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        known = self.check_index(source, index, config, stock_only=True)
        if not isinstance(replacements, Mapping) or alias(source, output) or output.seek(0, 2):
            fail("stream", "MAMIYA icon rebuild needs an independent destination")
        if set(replacements) - known.keys():
            fail("stream", "Unknown MAMIYA icon replacement key")
        image_codec = MamiyaIconImage()
        changes = {}
        for member in known.values():
            if member.key not in replacements:
                continue
            replacement = replacements[member.key]
            if alias(replacement, source) or alias(replacement, output):
                fail("stream", "MAMIYA icon replacement must use an independent stream")
            offset, size = member.state
            source.seek(offset)
            baseline = image_codec.decode(source.read(size), config)
            replacement.seek(0)
            updated = replacement.read(size + 1)
            view, = image_codec.decode(updated, config).frames
            if image_codec.encode(baseline, {"frame": view.png}, config) != updated:
                fail("image", "MAMIYA icon replacement changed immutable bytes")
            changes[offset] = updated
        source.seek(0)
        for offset, updated in changes.items():
            for block in self.blocks(source, offset - source.tell()):
                output.write(block)
            output.write(updated)
            source.seek(len(updated), 1)
        for block in self.blocks(source, SIZE - source.tell()):
            output.write(block)
        if output.tell() != SIZE:
            fail("source", "MAMIYA launcher output length differs")
        self.check_index(source, index, config)
