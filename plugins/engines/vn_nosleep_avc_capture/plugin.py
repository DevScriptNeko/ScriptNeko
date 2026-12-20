# SPDX-License-Identifier: GPL-3.0-only
"""Exact No Sleep capture with no public member exposed for browser editing."""

from hashlib import sha256
import re

from scriptneko.sdk import ArchiveIndex, GameAssetError


ID = "vn_nosleep_avc_capture:carrier"
VERSION = "1.0.0"
CHUNK = 1024**2


def require(value, message, code="variant"):
    if not value:
        raise GameAssetError(code, message)


class NoSleepCarrier:
    codec_id = ID
    version = VERSION
    api_version = 1
    can_write = True

    @staticmethod
    def validate_config(config):
        require(set(config) == {"size", "sha256"} and type(config["size"]) is int
                and 0 < config["size"] <= 384 * CHUNK and type(config["sha256"]) is str
                and re.fullmatch(r"[a-f0-9]{64}", config["sha256"]), "Invalid No Sleep carrier configuration", "config")

    def _read(self, source, config, copied=None):
        self.validate_config(config)
        source.seek(0, 2)
        require(source.tell() == config["size"], "No Sleep capture size changed", "source_fingerprint")
        source.seek(0)
        left = config["size"]
        digest = sha256()
        while left:
            block = source.read(min(CHUNK, left))
            require(isinstance(block, bytes) and 0 < len(block) <= min(CHUNK, left), "Truncated No Sleep capture")
            digest.update(block)
            if copied is not None:
                require(copied.write(block) == len(block), "Truncated No Sleep output")
            left -= len(block)
        require(digest.hexdigest() == config["sha256"], "No Sleep capture fingerprint changed", "source_fingerprint")

    def inspect(self, source, config):
        self._read(source, config)
        return ArchiveIndex(ID, (), (config["size"], config["sha256"]))

    def read_member(self, source, index, member_key, output, config):
        raise GameAssetError("unknown_member", "Prepared No Sleep movie captures have no editable SDK member")

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        require(index.codec_id == ID and not index.members and index.state == (config["size"], config["sha256"])
                and not replacements and source is not output, "No Sleep capture permits only exact passthrough")
        self._read(source, config, output)


def setup(context):
    context.register_archive_codec(NoSleepCarrier())
