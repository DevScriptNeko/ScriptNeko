# SPDX-License-Identifier: GPL-3.0-only
"""Exact streamed Unity6 Texture2D metadata for native Crunch payloads."""

from dataclasses import dataclass
from struct import pack_into
from scriptneko.sdk import GameAssetError
from .texture import Reader, string


@dataclass(frozen=True)
class CrunchRecord:
    width: int
    height: int
    mips: int
    complete_at: int
    offset_at: int
    size_at: int
    pixel_offset: int
    pixel_size: int
    resource: str


def describe(raw):
    r = Reader(raw, 0)
    string(r)
    r.boolean()
    r.align()
    w, h = r.number("i"), r.number("i")
    complete_at = r.pos
    complete = r.number("i")
    stripped, fmt, mips = r.number("i"), r.number("i"), r.number("i")
    if fmt != 29:
        return None
    if (
        not 1 <= w <= 8192
        or not 1 <= h <= 8192
        or stripped
        or not 1 <= mips <= max(w, h).bit_length()
        or not 64 <= complete <= 128 * 1024**2
    ):
        raise GameAssetError("variant", "Unknown native Mermaid Crunch geometry")
    r.boolean()
    if r.boolean():
        raise GameAssetError("variant", "Preprocessed Crunch is outside this variant")
    r.boolean()
    r.align()
    if string(r):
        raise GameAssetError(
            "variant", "Native Crunch mipmap group is outside this variant"
        )
    if r.boolean():
        raise GameAssetError("variant", "Streaming mipmaps are outside this variant")
    r.align()
    r.number("i")
    if r.number("i") != 1 or r.number("i") != 2:
        raise GameAssetError("variant", "Expected one native 2D Crunch texture")
    r.take(32)
    if r.count(65536):
        raise GameAssetError("variant", "Native Crunch platform data remains opaque")
    r.align()
    if r.count(128 * 1024**2):
        raise GameAssetError(
            "variant", "Only exact streamed Mermaid Crunch is qualified"
        )
    offset_at = r.pos
    offset = r.number("Q")
    size_at = r.pos
    size = r.number("I")
    resource = string(r, 4096)
    if r.pos != len(raw) or size != complete or not resource or offset > 512 * 1024**2:
        raise GameAssetError(
            "bounds", "Native Crunch stream does not close its exact metadata extent"
        )
    return CrunchRecord(
        w, h, mips, complete_at, offset_at, size_at, offset, size, resource
    )


def replace_stream(raw, record, offset, size):
    out = bytearray(raw)
    pack_into("<i", out, record.complete_at, size)
    pack_into("<Q", out, record.offset_at, offset)
    pack_into("<I", out, record.size_at, size)
    return bytes(out)
