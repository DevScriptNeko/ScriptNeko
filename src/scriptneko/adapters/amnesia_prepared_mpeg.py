# SPDX-License-Identifier: GPL-3.0-only
"""Qualified prepared-picture admission for two exact loose Amnesia MPEG-1 files."""

from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.adapters.narcissu_prepared_final_slice import PACK, PREFIX, starts
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_amnesia_memories_mpeg:windows-steam-359390-prepared-two-final-pictures', '1.0.0')
FOLDER = 'scriptneko-prepared-amnesia'
MAX_DONOR = 64 * 1024
GEOMETRY = bytes.fromhex('78043814')
DECODER_SHA = '1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'
HEX = re.compile(rb'[0-9a-f]{64}\Z')


@dataclass(frozen=True)
class Slot:
    name: str
    size: int
    sha: str
    frames: int
    first: int
    payload_start: int
    payload_end: int
    pieces: int
    audio_count: int
    audio_sha: str

    @property
    def upload(self):
        return f'{FOLDER}/{self.name.removeprefix("movie/").removesuffix(".mpeg")}.m1v'


SLOTS = {
    slot.name: slot for slot in (
        Slot('movie/df.mpeg', 2_752_512, '5245113c3fb16df5debca5a30d57462afc82a64fcb82ea523d7b645998517833',
             120, 108, 2_266_511, 2_312_749, 23, 0, 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
        Slot('movie/if.mpeg', 8_112_128, 'e98f769073778a53e8a2ee5a58bf5fe47914fbfaaaa48ca0ef5bc806adcfd55d',
             214, 204, 7_637_688, 7_687_285, 26, 170, '657268c42506f13348ea75acce2252961799af0aadab6251e47c54b6e3ebdd65'),
    )
}
UPLOADS = {slot.upload: slot for slot in SLOTS.values()}


def profile_data():
    return {'profile_id': PROFILE[0], 'version': PROFILE[1],
            'name': 'Amnesia: Memories — two prepared final MPEG-1 pictures',
            'engine': 'Loose MPEG-1 program streams', 'edition': 'Steam for Windows, app 359390',
            'description': 'Manual option for one prepared final-group picture in df.mpeg and if.mpeg. '
                           'Existing PF8 resources and all other movies are outside this recipe.',
            'source_locales': ['en'],
            'sources': [{'name': slot.name, 'sha256': slot.sha,
                         'archive': {'codec_id': 'resource_loose_raster:single-file', 'version': '1.0.0',
                                     'config': {'member_name': slot.name.split('/')[-1]}},
                         'rules': [{'pattern': slot.name.split('/')[-1], 'kind': 'passthrough'}]}
                        for slot in SLOTS.values()]}


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def selections(plan, extras, profile_lookup):
    related = [row for row in extras if row['path'].partition('/')[0].casefold() == FOLDER]
    if not related:
        return {}
    profile = profile_lookup()
    require(matches(profile), 'Choose the optional prepared Amnesia movie profile', 'lineage')
    require(len(related) == len(extras) and 1 <= len(related) <= len(SLOTS),
            'Supply only the prepared Amnesia video pictures')
    sources = {row['name']: row for row in plan['files']}
    declared = {row['name']: row for row in profile['sources']}
    require(len(sources) == len(plan['files']) == len(declared) == len(profile['sources']) == len(SLOTS)
            and sources.keys() == declared.keys() == SLOTS.keys(), 'Capture both exact Amnesia movie files', 'lineage')
    for name, slot in SLOTS.items():
        row, definition = sources[name], declared[name]
        require((row['path'], row['size'], row['sha256']) == (name, slot.size, slot.sha)
                and definition.get('sha256') == slot.sha
                and definition.get('archive', {}).get('codec_id') == 'resource_loose_raster:single-file',
                'Capture both exact Amnesia movie files', 'lineage')
    result = {}
    for row in related:
        slot = UPLOADS.get(row['path'])
        require(slot and slot.name not in result, 'Unknown or repeated Amnesia picture path')
        require(type(row['size']) is int and 26 < row['size'] <= MAX_DONOR,
                'Prepared Amnesia picture exceeds its upload budget', 'limit')
        result[slot.name] = row
    return result


def segments(raw):
    require(len(raw) % PACK == 0 and raw[:4] == PREFIX+b'\xba', 'Unexpected MPEG-1 program stream')
    video, audio = [], []
    for at in range(0, len(raw), PACK):
        end = at + PACK
        if raw[at:at+4] == PREFIX+b'\xba':
            require(raw[at+4] >> 4 == 2, 'Unexpected MPEG-1 pack header')
            at += 12
        while at < end:
            require(at+6 <= end and raw[at:at+3] == PREFIX, 'Unexpected MPEG-1 packet header')
            kind = raw[at+3]
            stop = at+6+int.from_bytes(raw[at+4:at+6], 'big')
            require(at+6 < stop <= end and kind in (0xbb, 0xbe, 0xc0, 0xe0), 'Invalid MPEG-1 packet bounds')
            if kind == 0xe0:
                cursor = at+6
                while cursor < stop and raw[cursor] == 255:
                    cursor += 1
                require(cursor < stop, 'Missing MPEG-1 video packet header')
                if raw[cursor] & 0xc0 == 0x40:
                    cursor += 2
                require(cursor < stop, 'Missing MPEG-1 video clock')
                clock = raw[cursor]
                require(clock == 15 or clock >> 4 in (2, 3), 'Unexpected MPEG-1 video clock')
                cursor += 1 if clock == 15 else 5 if clock >> 4 == 2 else 10
                require(cursor < stop, 'Missing MPEG-1 video payload')
                video.append((cursor, stop))
            elif kind == 0xc0:
                audio.append(raw[at:stop])
            at = stop
    return video, audio


def picture_slices(raw):
    require(26 < len(raw) <= MAX_DONOR and raw.startswith(PREFIX+b'\xb3') and not raw.endswith(PREFIX),
            'Supply one bounded elementary MPEG-1 picture')
    marks = list(starts(raw))
    require(marks[:3] == [(0, 0xb3), (12, 0xb8), (20, 0)] and len(marks) > 3
            and raw[4:8] == GEOMETRY and not raw[11] & 3,
            'The picture must use exact 1920×1080 MPEG-1 geometry, clock and matrices')
    require((raw[25] >> 3) & 7 == 1 and marks[3][0] > 25, 'The picture must be intra-coded')
    tail, end = marks[3:], len(raw)
    if tail[-1][1] == 0xb7:
        end = tail[-1][0]
        require(end == len(raw)-4, 'Unexpected bytes after the MPEG-1 sequence end')
        tail = tail[:-1]
    rows = [kind for _, kind in tail]
    require(rows and rows[0] == 1 and rows[-1] <= 68 and rows == sorted(set(rows)),
            'Expected ordered slices from one MPEG-1 picture')
    return raw[tail[0][0]:end]


def assemble(stock, donor, slot):
    require(SLOTS.get(slot.name) == slot and len(stock) == slot.size and sha256(stock).hexdigest() == slot.sha,
            'Amnesia movie differs from the admitted Steam source', 'lineage')
    video, audio = segments(stock)
    require(len(audio) == slot.audio_count and sha256(b''.join(audio)).hexdigest() == slot.audio_sha,
            'The exact Amnesia audio packets differ', 'lineage')
    slices = picture_slices(donor)
    slack = slot.payload_end - slot.payload_start - len(slices) - 4
    require(slack >= 0, 'The prepared picture does not fit the original MPEG-1 packet extent', 'limit')
    target = PREFIX+b'\xb2'+b'\xff'*slack+slices
    changed = bytearray(stock)
    logical = previous = pieces = covered = 0
    copies = []
    for low, high in video:
        start, end = max(logical, slot.payload_start), min(logical+high-low, slot.payload_end)
        if start < end:
            actual = low + start - logical
            if previous < actual:
                copies.append((previous, previous, actual-previous))
            changed[actual:actual+end-start] = target[start-slot.payload_start:end-slot.payload_start]
            previous = actual+end-start
            pieces += 1
            covered += end-start
        logical += high-low
    if previous < len(stock):
        copies.append((previous, previous, len(stock)-previous))
    require(pieces == slot.pieces and covered == len(target), 'The stock MPEG-1 extents differ', 'lineage')
    require(changed != stock and segments(changed) == (video, audio), 'The new MPEG-1 packet or audio structure differs')
    return changed, tuple(copies)


def compare_frame_tables(before, after, slot):
    def table(raw):
        required = (b'#tb 0: 1/90000', b'#dimensions 0: 1920x1080')
        require(all(item in raw.splitlines() for item in required), 'Decoded Amnesia geometry or clock differs')
        rows = [tuple(cell.strip() for cell in line.split(b',')) for line in raw.splitlines()
                if line and not line.startswith(b'#')]
        require(len(rows) == slot.frames and all(len(row) == 6 and row[0] == b'0'
                and row[3] == b'3003' and row[4] == b'3110400' and HEX.fullmatch(row[5]) for row in rows),
                'Unexpected Amnesia decoded frame table')
        return rows

    original, rebuilt = table(before), table(after)
    require(original[:slot.first] == rebuilt[:slot.first]
            and all(left[:-1] == right[:-1] for left, right in zip(original, rebuilt, strict=True))
            and original[slot.first][-1] != rebuilt[slot.first][-1],
            'The prepared Amnesia picture affects frames outside the approved last group or leaves its first frame unchanged')
    return sum(left[-1] != right[-1] for left, right in zip(original, rebuilt, strict=True))


def write_delta(slot, source, target, output, copies, check):
    if SLOTS.get(slot.name) != slot or not copies:
        raise PatchError('invalid_outputs')
    result = encode(source, target, output, slot.size, slot.size, copies, checkpoint=check)
    if result['original_sha256'] != slot.sha or result['literal_bytes'] != 0:
        raise PatchError('invalid_outputs')
    return result
