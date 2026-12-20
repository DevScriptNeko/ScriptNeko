# SPDX-License-Identifier: GPL-3.0-only
"""Read-only capture of the exact original Ward 2.1 movie sidecar."""
from hashlib import sha256
from scriptneko.sdk import ArchiveIndex, GameAssetError

CODEC_ID = "vn_unity_container:ward-video-sidecar"
STOCK_SIZE = 419_081_905
STOCK_SHA = "017223157e5710d6d4ce39c0a064ebeac1711c5fee47b6026293f045f6007eae"


class WardVideoSidecar:
    api_version = 1
    can_write = True
    version = "1.0.0"
    codec_id = CODEC_ID

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @staticmethod
    def validate_config(config):
        if dict(config) != {"variant": "ward-unity56-four-mp4-source-v1"}:
            raise GameAssetError("config", "Select the exact Ward movie sidecar capture")

    def inspect(self, source, config):
        self.validate_config(config)
        source.seek(0, 2)
        if source.tell() != STOCK_SIZE:
            raise GameAssetError("source_fingerprint", "Ward movie sidecar size differs from stock")
        return ArchiveIndex(self.codec_id, ())

    def read_member(self, source, index, key, output, config):
        raise GameAssetError("unknown_member", "Supply prepared Ward movies in the patch creator")

    def rebuild(self, source, index, replacements, output, config):
        if source is output or replacements or self.inspect(source, config) != index:
            raise GameAssetError("contract", "Movie sidecar capture only exports the original")
        source.seek(0)
        remaining = STOCK_SIZE
        checksum = sha256()
        while remaining:
            if self.cancellation is not None:
                self.cancellation.check()
            chunk = source.read(min(1024**2, remaining))
            if not chunk or output.write(chunk) != len(chunk):
                raise GameAssetError("output_changed", "Could not copy the Ward movie sidecar")
            remaining -= len(chunk)
            checksum.update(chunk)
        if source.read(1) or checksum.hexdigest() != STOCK_SHA:
            raise GameAssetError("source_changed", "Ward movie sidecar bytes changed")
