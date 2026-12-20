# SPDX-License-Identifier: GPL-3.0-only
"""Verify canonical native movie archive preparations against a pinned LOOPERS original."""
from hashlib import file_digest
from io import BytesIO
from struct import pack, unpack_from

from .archive import LucaPakCodec
from .loopers_pak import IMAGE_CONFIG, LoopersPak
from .loopers_webm_timing import webm_timing


PIN = "b37b7eab925237ff3f288022e48c67c68abcbf63b08ce230153920ce56cc8b3d"
IDS = range(701, 712)
EBML = bytes.fromhex("1a45dfa3")
MAX_STREAM_BYTES = 64 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def split(raw):
    require(len(raw) > 42 and raw[:4] == b"MVT\0", "Invalid LOOPERS MVT header")
    first_length, = unpack_from("<I", raw, 30)
    boundary = 34 + first_length
    require(4 <= first_length <= MAX_STREAM_BYTES and boundary <= len(raw) - 12,
            "Invalid first WebM extent")
    second_length, = unpack_from("<I", raw, boundary)
    require(4 <= second_length <= MAX_STREAM_BYTES and boundary + 4 + second_length + 4 == len(raw),
            "Invalid second WebM extent")
    first, second = raw[34:boundary], raw[boundary+4:-4]
    require(first.startswith(EBML) and second.startswith(EBML), "Missing MVT WebM signature")
    return raw[:30], (first, second), raw[-4:]


def compose(header, streams, trailer):
    return header + b"".join(pack("<I", len(part)) + part for part in streams) + trailer


def digest(stream):
    stream.seek(0)
    result = file_digest(stream, "sha256").hexdigest()
    stream.seek(0)
    return result


def inspect(source):
    require(digest(source) == PIN, "Select the original BGMOVIE.PAK for this exact LOOPERS edition")
    codec = LoopersPak()
    index = codec.inspect(source, IMAGE_CONFIG)
    members = {member.state.native_id: member for member in index.members}
    require(set(members) == set(IDS), "Unexpected MVT member IDs")
    return codec, index, members


def read_member(codec, source, index, member):
    output = BytesIO()
    codec.read_member(source, index, member.key, output, IMAGE_CONFIG)
    return output.getvalue()


def verify_prepared_archive(source, prepared, checkpoint=lambda: None):
    """Verify a canonical BGMOVIE.PAK rebuild without external media tools."""
    codec, index, members = inspect(source)
    prepared.seek(0, 2)
    require(0 < prepared.tell() <= 256 * 1024**2, "Prepared MVT archive exceeds the admitted size")
    candidate = codec.inspect(prepared, IMAGE_CONFIG)
    require([(m.key, m.name) for m in candidate.members] == [(m.key, m.name) for m in index.members],
            "Prepared archive changes native member identities")
    by_key = {m.key: m for m in candidate.members}
    changes, edited = {}, []
    for member_id, member in members.items():
        checkpoint()
        raw = read_member(codec, source, index, member)
        written = read_member(codec, prepared, candidate, by_key[member.key])
        if raw == written:
            continue
        before_header, before, before_trailer = split(raw)
        after_header, after, after_trailer = split(written)
        require((before_header, before_trailer) == (after_header, after_trailer), "Prepared archive changes MVT framing fields")
        for i, (old, new) in enumerate(zip(before, after, strict=True), 1):
            if old != new:
                require(webm_timing(old) == webm_timing(new), "Prepared archive changes WebM stream timing")
                edited.append((member_id, i))
        changes[member.key] = BytesIO(written)
    canonical = BytesIO()
    LucaPakCodec.rebuild(codec, source, index, changes, canonical, IMAGE_CONFIG)
    checkpoint()
    require(digest(prepared) == digest(canonical), "Prepared archive differs outside reviewed stream replacements")
    return tuple(edited)


