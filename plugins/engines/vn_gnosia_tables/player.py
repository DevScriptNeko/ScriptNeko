# SPDX-License-Identifier: GPL-3.0-only
"""GNOSIA Steam 1608290, depot 1608291 / 20264817. Unity player files and paired resS streams."""

from dataclasses import replace
from hashlib import sha256
from pathlib import PurePosixPath
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError
from plugins.vn_unity_container import texture
from plugins.vn_unity_container.coffee2_stream_package import Coffee2StreamPackage, TextRecord
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.naninovel_texture import NaninovelBlockTexture
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec

UNITY = "2019.4.17f1"
SHARED = "Gnosia_Data/sharedassets0.assets"
RESOURCES = "Gnosia_Data/resources.assets"
EMPTY_SHA256 = "7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527"
NS = "vn_gnosia_tables:player"
FAMILIES = {1: "alpha8", 4: "raw", 10: "bc1", 12: "bc3"}

# Path ID -> (native format, width, height, mip count, stored in the sidecar).
# Offsets vary after a lossless rebuild, while these identities stay fixed.
INVENTORY = {
    SHARED: {
        **{i: (1, size, size, 1, False) for i, size in ((18, 512), (19, 512), (20, 8192), (42, 4096))},
        **{i: (4, 62, 62, 1, True) for i in (21, 23, 24, 25, 27, 28, 31, 33, 36)},
        **{i: (10, 256, 256, 1, True) for i in (22, 26, 29, 39, 40, 41)},
        30: (4, 2048, 1125, 1, True),
        32: (10, 64, 64, 1, True),
        34: (10, 1280, 720, 1, True),
        35: (4, 790, 975, 1, True),
        37: (10, 16, 16, 1, True),
        38: (4, 1047, 960, 1, True),
    },
    RESOURCES: {7: (12, 512, 512, 10, True), 9: (1, 512, 512, 1, False), 10: (1, 1024, 1024, 1, True)},
}


def check(condition, message="Unexpected GNOSIA player layout"):
    if not condition:
        raise GameAssetError("variant", message)


class PlayerLayout:
    unity_version = UNITY

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        check(unity_version == UNITY)
        layout = texture.describe(prefix, UNITY, size, allow_blocks=True, allow_streaming_mipmaps=True)
        check(layout.native_format in FAMILIES)
        return layout


class PlayerImage(PlayerLayout, NaninovelBlockTexture):
    def accepts_format(self, native_format):
        return FAMILIES.get(native_format) == self.family

    def validate_tail(self, tail):
        # The normalized stream view ends at the pixels. Inline Alpha8 masks
        # retain Unity 2019's empty uint32 offset, size and path length.
        check(not tail or (self.family == "alpha8" and tail == bytes(12)))


class PlayerRaw(PlayerImage):
    codec_id, family, variant = NS + "-raw", "raw", "gnosia-player-raw-v1"


class PlayerBc1(PlayerImage):
    codec_id, family, variant = NS + "-bc1", "bc1", "gnosia-player-bc1-v1"


class PlayerBc3(PlayerImage):
    codec_id, family, variant = NS + "-bc3", "bc3", "gnosia-player-bc3-v1"


class PlayerAlpha8(PlayerImage):
    """Expose the single mask byte as an opaque grayscale pixel for editing."""

    codec_id, family, variant = NS + "-alpha8", "alpha8", "gnosia-player-alpha8-v1"
    parallel_decode = False

    def pixels(self, raw, width, height, native_format):
        self.check()
        rgba = bytearray(b"\xff") * (width * height * 4)
        rgba[0::4] = rgba[1::4] = rgba[2::4] = raw
        return bytes(rgba)

    def encode_pixels(self, original, width, height, pixels, native_format):
        gray = pixels[0::4]
        if (gray != pixels[1::4] or gray != pixels[2::4]
                or pixels[3::4] != b"\xff" * (width * height)):
            raise GameAssetError("representability", "Alpha8 masks require opaque grayscale pixels")
        return gray


IMAGES = (PlayerRaw, PlayerAlpha8, PlayerBc1, PlayerBc3)


class PlayerPackage(PlayerLayout, Coffee2StreamPackage):
    codec_id = NS
    unity_versions = (UNITY,)
    offset_format = "I"

    @staticmethod
    def validate_config(config):
        SerializedTexturePackageCodec.validate_config(config)
        asset = config["asset_file"]
        if (len(config) != 4 or config["unity_version"] != UNITY or asset not in INVENTORY
                or tuple(config["resource_files"]) != (asset + ".resS",)):
            raise GameAssetError("config", "Select one exact GNOSIA player file and its resS sidecar")

    def inline_tail(self, source, offset, count):
        if count == 12 and self.serialized.read(source, offset, count) == bytes(12):
            return bytes(12)
        return None

    def inspect(self, sources, config, *, context):
        try:
            sources, config = mapping(sources, 2), configuration(config)
        except ValueError as exc:
            raise GameAssetError("mapping", "Invalid GNOSIA player inputs") from exc
        self.validate_context(config, context=context)
        asset = config["asset_file"]
        if asset == SHARED and context.source_locale != "en":
            raise GameAssetError("config", "The GNOSIA dialogue tables select English")
        index = super().inspect(sources, config, context=context)
        inner = index.state.asset_index
        images = {m.state.path_id: m for m in inner.members if m.state.class_id in (28, 89)}
        if asset == RESOURCES:
            # 0 x 0 RGBA32 placeholder. No pixels or stream. Keep it opaque.
            empty = images.pop(8, None)
            check(empty is not None and empty.state.class_id == 28 and empty.size == 108)
            start = inner.state.data_offset + empty.state.relative_offset
            check(sha256(self.serialized.read(sources[asset], start, empty.size)).hexdigest() == EMPTY_SHA256)
        expected = INVENTORY[asset]
        check(images.keys() == expected.keys() and len(index.members) == len(expected),
              "Missing or unexpected GNOSIA Texture2D")
        members, ranges = [], []
        for member in index.members:
            n = inner.member(member.key).state.path_id
            view = member.state.layout
            check((view.native_format, view.width, view.height, view.mip_count, bool(view.stream_path))
                  == expected.get(n))
            if view.stream_path:
                check(view.stream_path == PurePosixPath(asset).name + ".resS" and view.stream_offset % 4 == 0)
                ranges.append((view.stream_offset, view.stream_offset + view.byte_count))
            family = FAMILIES[view.native_format]
            members.append(replace(member, name=f"player/{family}/p{n}.texture2d"))
        ranges.sort()
        check(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])), "Overlapping GNOSIA texture streams")
        if asset == SHARED:
            members.extend(self.english(sources[asset], inner))
        return ArchiveIndex(self.codec_id, tuple(members), index.state)

    def english(self, source, inner):
        from . import plugin

        seen = set()
        for member in inner.members:
            n = member.state.path_id
            if n not in plugin.SCRIPTS:
                continue
            check(member.state.class_id == 114 and 40 <= member.size <= plugin.LIMIT)
            offset = inner.state.data_offset + member.state.relative_offset
            raw = self.serialized.read(source, offset, member.size)
            check(unpack_from("<q", raw, 20)[0] == plugin.SCRIPTS[n])
            try:
                rows = plugin.fields(raw)
                signature = plugin.carrier_id(raw, rows)
                check(signature in plugin.ROLE_LINKS and all("|" not in row.text for row in rows))
            except FormatError as exc:
                raise GameAssetError("variant", "Unexpected GNOSIA language table") from exc
            seen.add(signature)
            yield ArchiveMember(member.key, f"english/p{n}.object", member.size, TextRecord(SHARED, offset, b"", b""))
        check(seen == plugin.ROLE_LINKS.keys(), "Missing GNOSIA English role table")

    def max_text_replacement_size(self, entry):
        from . import plugin

        return plugin.LIMIT

    def validate_text_replacement(self, entry, original, raw):
        from . import plugin

        plugin.Package.validate_text_replacement(self, entry, original, raw)
        try:
            plugin.RoleEnglish().parse(raw, {"variant": plugin.ROLE_SCHEMA})
        except FormatError as exc:
            raise GameAssetError("variant", "Invalid GNOSIA role table replacement") from exc

