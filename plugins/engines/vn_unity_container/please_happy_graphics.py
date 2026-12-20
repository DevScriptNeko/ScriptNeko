# SPDX-License-Identifier: GPL-3.0-only
"""Private Unity2021.3.40 native LDR layout; public loader closure is separate."""

from scriptneko.sdk import GameAssetError
from .texture import describe
from .somnium2_large import Somnium2LargeRaw
from .somnium2_rgba_image import Somnium2LosslessRgbaImage
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_storage import AppendUnityFSStorage
from .rgba_promotion_bundle import RgbaTextureBundle

UNITY = "2021.3.40f1"


class PleaseHappyLayout:
    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != UNITY:
            raise GameAssetError(
                "variant", "Select the reviewed Please Be Happy Unity2021.3.40 layout"
            )
        return describe(
            prefix,
            unity_version,
            size,
            allow_blocks=True,
            allow_bc7=True,
            allow_streaming_mipmaps=True,
        )


class PleaseHappyRaw(PleaseHappyLayout, Somnium2LargeRaw):
    codec_id = "vn_unity_container:private-please-happy-raw"
    unity_version = UNITY
    variant = "please-happy-unity2021-native-raw-views-v1"


class PleaseHappyRgbaImage(Somnium2LosslessRgbaImage):
    codec_id = "vn_unity_container:please-happy-lossless-rgba32"
    unity_version = UNITY
    variant = "please-happy-unity2021-lossless-bc-rgba32-v1"
    layout_type = PleaseHappyLayout
    raw_type = PleaseHappyRaw


class PleaseHappyPhysical(PleaseHappyLayout, RgbaPhysicalPackage):
    codec_id = "vn_unity_container:private-please-happy-rgba-physical"
    unity_versions = (UNITY,)

    def inline_tail(self, source, offset, count):
        if count not in (0, 16):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


class PleaseHappyStorage(AppendUnityFSStorage):
    qualified_unity_version = UNITY
    scope_formats = (8,)
    scope_flags = (0x243,)

    def inspect(self, source, config=None):
        index = super().inspect(source, config)
        if any(index.state.metadata[:16]):
            raise GameAssetError(
                "variant",
                "Native nonzero UnityFS info hashes are not qualified for this title",
            )
        return index


class PleaseHappyBundle(RgbaTextureBundle):
    codec_id = "vn_unity_container:private-please-happy-rgba-bundle"
    variant = "please-happy-unity2021-scoped-rgba-append-v1"
    storage_type = PleaseHappyStorage
    writer_type = PleaseHappyPhysical

    def source_aliases(self, member, resources, index):
        # This title only uses its current asset or bare-resource archive paths.
        return tuple(
            (alias, resource)
            for resource in resources
            for alias in (f"archive:/{resource}", f"archive:/{member.name}/{resource}")
        )

    @staticmethod
    def source_resources(member, resources):
        # Native metadata census proves each CAB uses its own .resS sidecar.
        # Every other original node remains owned by the outer bundle writer.
        return tuple(name for name in resources if name == member.name + ".resS")
