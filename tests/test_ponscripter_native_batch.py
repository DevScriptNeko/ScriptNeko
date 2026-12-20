# SPDX-License-Identifier: GPL-3.0-only
"""Owned NSA/NBZ input and genuine SDK batch transactions."""

from io import BytesIO
import pytest
from plugins.vn_ponscripter.nbz_archive import NSANBZArchiveCodec, NBZ_VARIANT
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_nsa_nbz import fixture

CFG = {"variant": NBZ_VARIANT}


def test_ordered_mixed_batch_checks_directory_twice_not_per_member():
    class Counted(NSANBZArchiveCodec):
        scans = 0

        def inspect(self, source, config):
            self.scans += 1
            return super().inspect(source, config)

    files = [
        (f"owned-{i}.bin", f"Own payload{i}".encode() * 100, 0 if i % 2 else 4, None)
        for i in range(30)
    ]
    raw = fixture(files)
    source = BytesIO(raw)
    codec = Counted()
    index = codec.inspect(source, CFG)
    codec.scans = 0
    assets = GameAssetRegistry()
    assets.register_archive_codec(codec)
    seen = []
    keys = tuple(m.key for m in reversed(index.members))

    def consumer(member, data):
        seen.append((member.key, data))
        source.seek(0)  # Consumers must not redirect the next member's read.

    assets.read_members(codec.codec_id, source, index, keys, consumer, CFG)
    assert [key for key, _ in seen] == list(keys)
    assert [data for _, data in seen] == [v[1] for v in reversed(files)]
    assert codec.scans == 2 and source.getvalue() == raw


def test_batch_detects_unselected_body_change_after_callback():
    source = BytesIO(fixture())
    codec = NSANBZArchiveCodec()
    index = codec.inspect(source, CFG)
    assets = GameAssetRegistry()
    assets.register_archive_codec(codec)

    def consumer(member, data):
        source.seek(-1, 2)
        source.write(b"X")

    with pytest.raises(GameAssetError, match="source bytes changed"):
        assets.read_members(
            codec.codec_id, source, index, (index.members[0].key,), consumer, CFG
        )


def test_batch_rejects_corrupt_native_nbz_crc():
    source = BytesIO(fixture())
    codec = NSANBZArchiveCodec()
    index = codec.inspect(source, CFG)
    nbz = next(m for m in index.members if m.state.method == 4)
    source.seek(nbz.state.offset + nbz.state.stored - 1)
    old = source.read(1)
    source.seek(-1, 1)
    source.write(bytes([old[0] ^ 128]))
    assets = GameAssetRegistry()
    assets.register_archive_codec(codec)
    with pytest.raises(GameAssetError):
        assets.read_members(
            codec.codec_id, source, index, (nbz.key,), lambda member, data: None, CFG
        )


def test_chunk_cursor_is_closed_against_cancellation_hook_seeks():
    payload = b"Own bytes" * 20000
    source = BytesIO(fixture([("own.bin", payload, 0, None)]))

    class SeekOnCheck:
        def check(self):
            source.seek(0)

    codec = NSANBZArchiveCodec(SeekOnCheck())
    index = codec.inspect(source, CFG)
    assets = GameAssetRegistry()
    assets.register_archive_codec(codec)
    seen = []
    assets.read_members(
        codec.codec_id,
        source,
        index,
        (index.members[0].key,),
        lambda member, data: seen.append(data),
        CFG,
    )
    assert seen == [payload]
