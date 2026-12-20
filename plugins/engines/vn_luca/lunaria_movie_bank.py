# SPDX-License-Identifier: GPL-3.0-only
"""Local prepared MVT exchange for the exact LUNARiA BGMOVIE archive."""
from hashlib import file_digest
from io import BytesIO
from struct import pack, unpack_from

from .archive import LucaPakCodec
from .loopers_pak import HASH_IMAGE_CONFIG, LoopersPak
from .loopers_webm_timing import (
    SEGMENT, TRACK, TRACKS, VIDEO, children, elements, webm_timing,
)


PIN = '65eae862f88cae444267a597bcc8dd89b3414eda05962a3e732a9a4e325a155d'
IDS = range(701, 726)
PREPARED = frozenset({704, 715, 716, 717})
EBML = bytes.fromhex('1a45dfa3')
MAX_STREAM = 64 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pin(source):
    source.seek(0)
    result = file_digest(source, 'sha256').hexdigest()
    source.seek(0)
    return result


def split(body):
    require(len(body) >= 38 and body[:4] == b'MVT\0', 'Expected a native single WebM MVT resource')
    length, = unpack_from('<I', body, 30)
    require(4 <= length <= MAX_STREAM and length == len(body) - 34 and body[34:38] == EBML,
            'MVT WebM length or signature differs from the single-stream envelope')
    return body[:30], body[34:]


def picture_layout(payload):
    view = memoryview(payload)
    _, segment = tuple(elements(view, 0, len(view)))
    require(segment[0] == SEGMENT, 'Expected one pinned WebM segment')
    tracks, = ((start, stop) for key, start, stop in elements(view, *segment[1:]) if key == TRACKS)
    track = children(view, tracks)[TRACK]
    fields = children(view, track)
    visual = children(view, fields[VIDEO])
    require(0x63A2 not in fields and 0x53C0 not in visual,
            'Unexpected codec-private or separate WebM alpha data')
    return tuple((key, int.from_bytes(view[start:stop], 'big'))
                 for key, (start, stop) in sorted(visual.items())
                 if key in {0xB0, 0xBA, 0x54B0, 0x54BA, 0x54B2, 0x54B3, 0x54AA, 0x54BB, 0x54CC, 0x54DD})


def prepare(carrier, replacement):
    header, original = split(carrier)
    source_timing, result_timing = webm_timing(original), webm_timing(replacement)
    require(source_timing == result_timing and source_timing.codec == b'V_VP9',
            'Prepared WebM changes the native VP9 timing or geometry')
    require(picture_layout(original) == picture_layout(replacement), 'Prepared WebM changes the picture display extent')
    return header + pack('<I', len(replacement)) + replacement


def open_bank(source):
    require(pin(source) == PIN, 'Expected the exact LUNARiA BGMOVIE.PAK original')
    codec = LoopersPak()
    index = codec.inspect(source, HASH_IMAGE_CONFIG)
    members = {member.state.native_id: member for member in index.members}
    require(tuple(members) == tuple(IDS) and index.state.checksum_at is not None,
            'Original LUNARiA movie bank roster or checksum table differs')
    return codec, index, members


def read_member(codec, source, index, member):
    stream = BytesIO()
    codec.read_member(source, index, member.key, stream, HASH_IMAGE_CONFIG)
    return stream.getvalue()


EXTRA_PREPARED = frozenset([701, 702, 703, 705, 707, 708, 709, 710, 711, 712, 714, 718, 719, 720, 721, 722, 723])
EXTRA_PROFILE = ('profile_lunaria_mvt_referenced:windows-local-native-authored-en-confirmed-motion', '1.7.1')
CREDIT_MOTION_PROFILE = ('profile_lunaria:windows-local-native-authored-en-credits-and-confirmed-motion', '1.10.0')
UNIFIED_OPENINGS_PROFILE = ('profile_lunaria:windows-local-native-authored-en-verified-openings-and-motion', '1.11.0')
SIX_OPENING_WINDOWS_PROFILE = ('profile_lunaria:windows-local-native-authored-en-six-opening-windows-motion', '1.12.0')
EXTRA_PROFILES = frozenset({EXTRA_PROFILE, CREDIT_MOTION_PROFILE, UNIFIED_OPENINGS_PROFILE, SIX_OPENING_WINDOWS_PROFILE})
from .lunaria_referenced_mvt import SELECTIVE, verify_selective


PACKED_AUXILIARY = {701: (960, 0, 960, 540), 703: (0, 480, 1280, 480), 705: (0, 540, 1920, 540)}


def verify_prepared_archive(source, prepared, checkpoint=lambda: None):
    return _verify_prepared_archive(source, prepared, checkpoint, PREPARED, None)


def verify_additional_prepared_archive(source, prepared, checkpoint, profile, verify_auxiliary=None):
    require(profile in EXTRA_PROFILES, 'Extra LUNARiA movie archive requires its exact optional recipe')
    return _verify_prepared_archive(source, prepared, checkpoint, PREPARED | EXTRA_PREPARED, verify_auxiliary)


def _verify_prepared_archive(source, prepared, checkpoint, admitted, verify_auxiliary):
    codec, baseline, members = open_bank(source)
    prepared.seek(0, 2)
    require(0 < prepared.tell() <= 512 * 1024**2, 'Prepared movie bank exceeds the native output bound')
    updated = codec.inspect(prepared, HASH_IMAGE_CONFIG)
    require([(m.key, m.name) for m in baseline.members] == [(m.key, m.name) for m in updated.members],
            'Prepared movie bank changes native identities or names')
    replacements = {}
    for native_id, member in members.items():
        checkpoint()
        old = read_member(codec, source, baseline, member)
        new = read_member(codec, prepared, updated, updated.member(member.key))
        if old == new:
            continue
        require(native_id in admitted, 'Prepared movie bank changes an unadmitted member')
        _, payload = split(new)
        require(prepare(old, payload) == new, 'Prepared movie bank changes the native MVT header')
        if native_id in SELECTIVE or native_id in PACKED_AUXILIARY:
            _, original_payload = split(old)
        if native_id in SELECTIVE:
            verify_selective(native_id, original_payload, payload, checkpoint)
        if native_id in PACKED_AUXILIARY:
            require(callable(verify_auxiliary), 'Packed LUNARiA MVT auxiliary verifier is unavailable')
            require(verify_auxiliary(original_payload, payload, PACKED_AUXILIARY[native_id],
                                     len(webm_timing(original_payload).timestamps), checkpoint) is True,
                    'Packed LUNARiA MVT changes original auxiliary pixels')
        replacements[member.key] = BytesIO(new)
    candidate = DigestOutput()
    LucaPakCodec.rebuild(codec, source, baseline, replacements, candidate, HASH_IMAGE_CONFIG)
    checkpoint()
    require(candidate.hexdigest() == pin(prepared), 'Prepared movie bank differs outside canonical replacements')
    require(pin(source) == PIN, 'Original LUNARiA movie bank changed during verification')
    return tuple(native_id for native_id, member in members.items() if member.key in replacements)


class DigestOutput:
    """Represent an append-only binary sink without another archive on disk."""
    def __init__(self):
        from hashlib import sha256
        self.position = 0
        self.length = 0
        self.hash = sha256()

    def tell(self):
        return self.position

    def seek(self, target, whence=0):
        base = self.length if whence == 2 else self.position if whence == 1 else 0
        self.position = base + target
        return self.position

    def write(self, raw):
        require(self.position == self.length, 'Canonical PAK appender tried to rewrite existing bytes')
        self.hash.update(raw)
        self.position += len(raw)
        self.length += len(raw)
        return len(raw)

    def hexdigest(self):
        return self.hash.hexdigest()
