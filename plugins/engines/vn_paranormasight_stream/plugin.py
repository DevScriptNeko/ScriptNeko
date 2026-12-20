# SPDX-License-Identifier: GPL-3.0-only
"""PARANORMASIGHT. Preserve the native 2021 texture streaming layout."""

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container.coffee2_stream_package import Coffee2StreamPackage
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec


class ParanormasightPackage(Coffee2StreamPackage):
    """App-specific 64-bit StreamingInfo writer using the shared append-only path."""

    codec_id = "vn_paranormasight_stream:textures"
    version = "1.0.0"
    unity_versions = ("2021.3.8f1",)
    offset_format = "Q"
    max_source = 512 * 1024**2
    max_group = 768 * 1024**2

    @staticmethod
    def validate_config(config):
        SerializedTexturePackageCodec.validate_config(config)
        asset = "PARANORMASIGHT_Data/sharedassets0.assets"
        if (
            set(config) != {"variant", "unity_version", "asset_file", "resource_files"}
            or config["unity_version"] != "2021.3.8f1"
            or config["asset_file"] != asset
            or tuple(config["resource_files"]) != (asset + ".resS",)
        ):
            raise GameAssetError("config", "Wrong native file selection")


def setup(context):
    context.register_package_codec(ParanormasightPackage())
    from .honjo_package import HonjoDialoguePackage
    from .honjo_text import HonjoText
    context.register_package_codec(HonjoDialoguePackage())
    context.register_format(HonjoText())
    from .honjo_complete import HonjoCompleteArchive
    context.register_archive_codec(HonjoCompleteArchive())
    from .honjo_archives import HonjoTextureArchive
    context.register_archive_codec(HonjoTextureArchive())
    from .honjo_r8 import HonjoR8Archive
    context.register_archive_codec(HonjoR8Archive())
    from .honjo_archives import HonjoBc7
    context.register_image_codec(HonjoBc7())
    from .honjo_complete import HonjoCompleteBc3
    context.register_image_codec(HonjoCompleteBc3())
    from .honjo_large import HonjoLargeRaw
    context.register_image_codec(HonjoLargeRaw())
    from .honjo_r8 import HonjoR8Image
    context.register_image_codec(HonjoR8Image())
    from .honjo_outer_package import HonjoOuterTexturePackage
    context.register_package_codec(HonjoOuterTexturePackage())
