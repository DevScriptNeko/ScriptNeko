# SPDX-License-Identifier: GPL-3.0-only
"""Private Buried Stars2017.4.36f1 raw/BC1/BC3/BC7 and inline-font layouts."""

from scriptneko.sdk import GameAssetError, ArchiveIndex, NativePackageContext
from collections.abc import Mapping
from .snapshot import same
from .texture_package import VARIANT as PACKAGE_VARIANT
from .corpse_factory_texture import (
    CorpseFactoryTextureLayout,
    CorpseFactoryBc1,
    CorpseFactoryBc3,
    CorpseFactoryBc7,
)
from .naninovel_texture import NaninovelBlockTexture
from .texture_package import SerializedTexturePackageCodec
from .coffee2_stream_package import Coffee2StreamPackage
from .seabed_texture_archive import SeaBedTextureArchive

UNITY = "2017.4.36f1"


class BuriedNativeLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class EmptyStreamTail:
    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 12) or any(tail):
            raise GameAssetError(
                "variant", "Preserve exact native Buried Stars empty StreamingInfo"
            )


class BuriedNativeRaw(EmptyStreamTail, BuriedNativeLayout, NaninovelBlockTexture):
    codec_id = "vn_unity_container:buried-native-raw"
    variant = "buried-native-2017-raw-empty-stream-v1"
    family = "raw"


class BuriedNativeBc1(EmptyStreamTail, BuriedNativeLayout, CorpseFactoryBc1):
    codec_id = "vn_unity_container:buried-native-bc1"
    variant = "buried-native-2017-bc1-empty-stream-v1"


class BuriedNativeBc3(EmptyStreamTail, BuriedNativeLayout, CorpseFactoryBc3):
    codec_id = "vn_unity_container:buried-native-bc3"
    variant = "buried-native-2017-bc3-empty-stream-v1"


class BuriedNativeBc7(EmptyStreamTail, BuriedNativeLayout, CorpseFactoryBc7):
    codec_id = "vn_unity_container:buried-native-bc7"
    variant = "buried-native-2017-bc7-empty-stream-v1"


class BuriedNativeProjection(BuriedNativeLayout, SerializedTexturePackageCodec):
    def inline_tail(self, source, offset, count):
        if count != 12:
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


class BuriedNativeWriter(BuriedNativeLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)
    offset_format = "I"


class BuriedNativeArchive(SeaBedTextureArchive):
    codec_id = "vn_unity_container:buried-native-graphics"
    variant = "buried-native-2017-all-raw-bcn-v1"
    projection_type = BuriedNativeProjection
    writer_type = BuriedNativeWriter
    single_group = False


class BuriedNativeRoot(BuriedNativeWriter):
    codec_id = "vn_unity_container:buried-native-root-graphics"
    inline_tail = BuriedNativeProjection.inline_tail
    max_source = 512 * 1024**2


class BuriedNativeInlineRoot:
    api_version, version, can_write = 1, "1.0.0", True
    batch_read_api_version = 1
    codec_id = "vn_unity_container:buried-native-inline-root"
    variant = "buried-native-inline-root2017-v1"
    context = NativePackageContext("en", "und")
    parameters = dict(
        variant=PACKAGE_VARIANT,
        unity_version=UNITY,
        asset_file="inline.assets",
        resource_files=[],
    )

    def __init__(self, cancellation=None):
        self.native = BuriedNativeRoot(cancellation)

    def validate_config(self, cfg):
        if not isinstance(cfg, Mapping) or dict(cfg) != {"variant": self.variant}:
            raise GameAssetError(
                "config", "Select the exact inline Buried Stars root variant"
            )

    def inspect(self, source, cfg):
        self.validate_config(cfg)
        inner = self.native.inspect(
            {"inline.assets": source}, self.parameters, context=self.context
        )
        return ArchiveIndex(self.codec_id, inner.members, inner)

    def checked(self, source, index, cfg):
        fresh = self.inspect(source, cfg)
        if not same(fresh, index):
            raise GameAssetError("snapshot", "Buried Stars inline root changed")
        return fresh

    def read_member(self, source, index, key, out, cfg):
        fresh = self.checked(source, index, cfg)
        self.native.read_member(
            {"inline.assets": source},
            fresh.state,
            key,
            out,
            self.parameters,
            context=self.context,
        )

    def read_members(self, source, index, keys, opened, cfg):
        fresh = self.checked(source, index, cfg)
        self.native.read_members(
            {"inline.assets": source},
            fresh.state,
            keys,
            opened,
            self.parameters,
            context=self.context,
        )
        self.checked(source, index, cfg)

    def rebuild(self, source, index, replacements, out, cfg):
        fresh = self.checked(source, index, cfg)
        self.native.rebuild(
            {"inline.assets": source},
            fresh.state,
            replacements,
            {"inline.assets": out},
            self.parameters,
            context=self.context,
        )
        self.checked(source, index, cfg)
