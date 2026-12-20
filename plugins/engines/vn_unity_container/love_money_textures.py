"""Unity 6 build with explicitly stripped version labels. SPDX-License-Identifier: GPL-3.0-only"""
from scriptneko.sdk import GameAssetError

from .coffee2_stream_package import Coffee2StreamPackage
from .extended_bundle import PlainUnityFSArchiveCodec
from .oxenfree_assets import UNITY, OxenfreeTextureLayout
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec

STRIPPED = '0.0.0'


class StrippedUnity6Bundle(PlainUnityFSArchiveCodec):
    formats = (8,)

    @staticmethod
    def engine_version(player, engine):
        if (player, engine) != (b'5.x.x', b'0.0.0'):
            raise GameAssetError('version', 'Unexpected stripped Unity bundle labels')
        return (6000, 0, 59)


class StrippedMovieBundle(StrippedUnity6Bundle):
    """Read-only UnityFS v8, restricted to the stripped engine labels."""
    codec_id = 'vn_unity_container:unityfs-stripped-video'
    variant = 'unityfs-stripped-video-v1'
    can_write = False

    def rebuild(self, *args, **kwargs):
        raise GameAssetError('unsupported', 'Movie bundle access is read-only')


class StrippedTextureLayout:
    @staticmethod
    def validate_config(config):
        if config.get('unity_version') != STRIPPED:
            raise GameAssetError('config', 'Select the exact stripped Unity texture label')
        SerializedTexturePackageCodec.validate_config(dict(config, unity_version=UNITY))

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != STRIPPED:
            raise GameAssetError('version', 'Unsupported stripped Unity texture label')
        return OxenfreeTextureLayout.describe_texture(prefix, UNITY, size)

    member_name = staticmethod(OxenfreeTextureLayout.member_name)


class LoveMoneyTextureProjection(StrippedTextureLayout, SerializedTexturePackageCodec):
    pass


class LoveMoneyTextureWriter(StrippedTextureLayout, Coffee2StreamPackage):
    unity_versions = (STRIPPED,)


class LoveMoneyTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:love-money-texture-archive'
    variant = 'love-money-unity6-stripped-textures-v1'
    projection_type = LoveMoneyTextureProjection
    writer_type = LoveMoneyTextureWriter

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.bundle = StrippedUnity6Bundle(cancellation)
