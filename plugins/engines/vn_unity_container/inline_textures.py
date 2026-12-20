"""Single native SerializedFile, inline raw textures. GPL-3.0-only."""
from collections.abc import Mapping

from scriptneko.sdk import ArchiveIndex, GameAssetError, NativePackageContext
from .texture_package import SerializedTexturePackageCodec, VARIANT as PACKAGE
from .freeze import configuration as capture_configuration

VARIANT = "serialized-inline-raw-textures-v1"
NAME = "native.assets"
CONTEXT = NativePackageContext("und", "und")


class InlineSerializedTextureCodec:
    api_version = 1
    codec_id = "vn_unity_container:inline-raw-textures"
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.package = SerializedTexturePackageCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "unity_version"}
                or config["variant"] != VARIANT):
            raise GameAssetError("config", "Select the exact inline-only SerializedFile texture variant")
        SerializedTexturePackageCodec.validate_config(InlineSerializedTextureCodec.params(config))

    @staticmethod
    def params(config):
        return {"variant": PACKAGE, "asset_file": NAME, "resource_files": [], "unity_version": config["unity_version"]}

    def config(self, config):
        try:
            result = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "Inline texture configuration cannot be captured") from error
        self.validate_config(result)
        return result

    def inspect(self, source, config):
        config = self.config(config)
        inner = self.package.inspect({NAME: source}, self.params(config), context=CONTEXT)
        return ArchiveIndex(self.codec_id, inner.members, inner.state)

    @staticmethod
    def inner(index):
        if type(index) is not ArchiveIndex or index.codec_id != InlineSerializedTextureCodec.codec_id:
            raise GameAssetError("snapshot", "An inline native texture snapshot is required")
        if any(index._members_by_key.get(member.key) is not member for member in index.members):
            raise GameAssetError("snapshot", "Inline native texture lookup was changed")
        return ArchiveIndex(SerializedTexturePackageCodec.codec_id, index.members, index.state)

    def read_member(self, source, index, key, output, config):
        config = self.config(config)
        self.package.read_member({NAME: source}, self.inner(index), key, output, self.params(config), context=CONTEXT)

    def rebuild(self, source, index, replacements, output, config):
        config = self.config(config)
        self.package.rebuild({NAME: source}, self.inner(index), replacements, {NAME: output}, self.params(config), context=CONTEXT)
