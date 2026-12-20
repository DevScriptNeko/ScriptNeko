# SPDX-License-Identifier: GPL-3.0-only
"""Write the exact Kunado XP3 append structure in the existing stock delta format."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack, unpack_from

from .delta import BLOCK, CHUNK, MAGIC, MAX_BYTES, _check, _xor
from .errors import PatchError
from .kunado_ofl_native import TITLE_PROFILE


PROFILE = ("profile_kunado_speakers:windows-1934910-en-native-ui-prepared-wmv-v4", "1.5.0")
SOURCE_SIZE = 946_558_437
SOURCE_SHA256 = "118918d333a1099530540e406d66c216445b60ef4561662584b66b64236c92df"


def applies(profile, name, path):
    return (profile["profile_id"], profile["version"]) in (PROFILE, TITLE_PROFILE) and name == path == "video.xp3"


def encode(original, target, output, original_size, output_size, checkpoint, progress):
    if original_size != SOURCE_SIZE or not original_size < output_size <= MAX_BYTES:
        raise PatchError("invalid_outputs")
    baseline, revised = sha256(), sha256()

    def read(stream, size, checksum, code):
        raw = stream.read(size)
        if len(raw) != size:
            raise PatchError(code)
        checksum.update(raw)
        return raw

    def source_and_target(size):
        _check(checkpoint)
        return (read(original, size, baseline, "source_changed"), read(target, size, revised, "output_changed"))

    def report(offset):
        if progress:
            progress(offset)

    tail = original_size % BLOCK
    copied_until = original_size - (BLOCK + tail if tail else 0)
    with GzipFile(fileobj=output, mode="wb", compresslevel=6, mtime=0, filename="") as wire:
        wire.write(MAGIC + pack("<QQ", original_size, output_size))
        stock_header, new_header = source_and_target(BLOCK)
        old_pointer, new_pointer = (unpack_from("<Q", data, 11)[0] for data in (stock_header, new_header))
        if (stock_header[:11] != new_header[:11] or stock_header[19:] != new_header[19:]
                or not 19 <= old_pointer < original_size <= new_pointer < output_size):
            raise PatchError("output_changed")
        wire.write(b"X" + pack("<QI", 0, BLOCK) + _xor(stock_header, new_header))
        report(BLOCK)
        for offset in range(BLOCK, copied_until, BLOCK):
            before, after = source_and_target(BLOCK)
            if before != after:
                raise PatchError("output_changed")
            wire.write(b"C" + pack("<QI", offset, BLOCK))
            report(offset + BLOCK)
        if tail:
            tail_size = original_size - copied_until
            before, after = source_and_target(tail_size)
            if before != after:
                raise PatchError("output_changed")
            # The v2 mask command can reference the final partial stock block.
            wire.write(b"X" + pack("<QI", copied_until, tail_size) + bytes(tail_size))
        if original.read(1) or baseline.hexdigest() != SOURCE_SHA256:
            raise PatchError("source_changed")
        for offset in range(original_size, output_size, CHUNK):
            _check(checkpoint)
            raw = read(target, min(CHUNK, output_size - offset), revised, "output_changed")
            wire.write(b"A" + pack("<I", len(raw)) + raw)
            report(offset + len(raw))
        if target.read(1):
            raise PatchError("output_changed")
        wire.write(b"E")
    return {"original_sha256": baseline.hexdigest(), "output_sha256": revised.hexdigest()}