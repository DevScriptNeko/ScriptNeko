# SPDX-License-Identifier: GPL-3.0-only
"""Project the shared five-image GL atlas without opening NG system script bodies."""
from contextlib import nullcontext
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument

from .ng_bra_archive import body, index, length, read, rebuild
from .ng_exgr_graphics import HEADER, NgBc7, VARIANT as BC7_VARIANT
from .ng_graphic_projection import EXGR


ARCHIVE_ID = 'vn_spirit_hunter_ng_bra:system-gl'
IMAGE_ID = 'vn_spirit_hunter_ng_bra:exgr-system-gl'
VARIANT = 'spirit-hunter-ng-system-gl-v1'
VERSION = '1.0.0'
DIMENSIONS = ((1024, 1024), (2048, 2048), (4096, 2048), (4096, 2048), (1920, 1080))
SENTINEL = 0xCDCD


def check_config(config):
    if dict(config) != {'variant': VARIANT}:
        raise GameAssetError('config', 'Select the exact NG system graphic variant')


def normalized_plane(raw):
    if len(raw) <= HEADER.size:
        raise GameAssetError('bounds', 'Missing NG system graphic pixels')
    size, pitch, w, h, x, y, w2, h2, kind, ordinal, flags, a, b, c = HEADER.unpack_from(raw)
    if (ordinal >= len(DIMENSIONS) or (w, h) != DIMENSIONS[ordinal] or (w, h) != (w2, h2)
            or (x, y, flags, a, b, c) != (SENTINEL,) * 6 or kind != 9
            or pitch != 4 * w or size != w * h or len(raw) != HEADER.size + size
            or not all(raw[HEADER.size::16])):
        raise GameAssetError('variant', 'Unknown native NG system atlas plane')
    header = HEADER.pack(size, pitch, w, h, 0, 0, w, h, 0, 0, 0, 0, 0, 0)
    return ordinal, header + raw[HEADER.size:]


def planes(data):
    if len(data) < EXGR.size or EXGR.unpack_from(data) != (b'EXGr', len(DIMENSIONS), 0):
        raise GameAssetError('variant', 'Expected the five-plane NG system atlas')
    offset = EXGR.size
    spans = []
    for i in range(len(DIMENSIONS)):
        if offset + HEADER.size > len(data):
            raise GameAssetError('bounds', 'Truncated NG system atlas descriptor')
        end = offset + HEADER.size + HEADER.unpack_from(data, offset)[0]
        ordinal, _ = normalized_plane(data[offset:end])
        if ordinal != i:
            raise GameAssetError('variant', 'NG system atlas ordinal differs')
        key = f'gl-{i:02}'
        spans.append((key, offset, end))
        offset = end
    if offset != len(data):
        raise GameAssetError('bounds', 'Unknown bytes follow NG system atlas')
    return tuple(spans)


class NgSystemArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ARCHIVE_ID
    version = VERSION
    can_write = True

    @staticmethod
    def validate_config(config):
        check_config(config)

    def inspect(self, source, config):
        check_config(config)
        state = index(source, system=True)
        carrier = next(row for row in state.entries if row.name == 'GL.exg')
        spans = planes(body(source, carrier))
        members = tuple(ArchiveMember(key, f'{key}.bc7', end - start) for key, start, end in spans)
        return ArchiveIndex(ARCHIVE_ID, members, (state, carrier, spans))

    def checked(self, source, prior, config):
        check_config(config)
        if type(prior) is not ArchiveIndex or prior.codec_id != ARCHIVE_ID:
            raise GameAssetError('snapshot', 'NG system archive type changed')
        state, carrier, spans = prior.state
        if index(source, system=True) != state:
            raise GameAssetError('snapshot', 'NG system archive snapshot changed')
        return state, carrier, {key: (start, end) for key, start, end in spans}

    def read_member(self, source, prior, key, output, config):
        self.read_members(source, prior, (key,), lambda _: nullcontext(output), config)

    def read_members(self, source, prior, keys, open_output, config):
        _, carrier, spans = self.checked(source, prior, config)
        if type(keys) is not tuple or len(keys) > len(spans) or len(keys) != len(set(keys)):
            raise GameAssetError('contract', 'Expected distinct NG system atlas keys')
        data = body(source, carrier)
        for key in keys:
            prior.member(key)
            start, end = spans[key]
            with open_output(key) as target:
                if target is source or length(target):
                    raise GameAssetError('stream', 'NG system atlas requires an empty output')
                for at in range(start, end, 1024 * 1024):
                    chunk = data[at:min(at + 1024 * 1024, end)]
                    if target.write(chunk) != len(chunk):
                        raise GameAssetError('stream', 'NG system atlas output stopped early')
        self.checked(source, prior, config)

    def rebuild(self, source, prior, replacements, output, config):
        state, carrier, spans = self.checked(source, prior, config)
        updates = {}
        if replacements:
            data = bytearray(body(source, carrier))
            for key, stream in replacements.items():
                prior.member(key)
                start, end = spans[key]
                if stream is source or stream is output or length(stream) != end - start:
                    raise GameAssetError('stream', 'NG system atlas replacement changes native extent')
                stream.seek(0)
                edited = read(stream, end - start)
                normalized_plane(edited)
                if edited[:HEADER.size] != data[start:start + HEADER.size]:
                    raise GameAssetError('metadata', 'NG system atlas replacement changes descriptor')
                data[start:end] = edited
            updates[carrier.key] = bytes(data)
        rebuild(source, state, updates, output, system=True)


class NgSystemBc7:
    api_version = 1
    codec_id = IMAGE_ID
    version = VERSION
    can_write = True

    @staticmethod
    def validate_config(config):
        check_config(config)

    def decode(self, raw, config):
        check_config(config)
        _, normalized = normalized_plane(raw)
        base = NgBc7().decode(normalized, {'variant': BC7_VARIANT})
        return ImageDocument(IMAGE_ID, raw, base.frames, (sha256(raw).digest(), base.state))

    def encode(self, document, replacements, config):
        check_config(config)
        raw = document.raw
        if document.codec_id != IMAGE_ID or sha256(raw).digest() != document.state[0]:
            raise GameAssetError('snapshot', 'NG system atlas snapshot changed')
        if not replacements:
            return raw
        _, normalized = normalized_plane(raw)
        base = ImageDocument(NgBc7.codec_id, normalized, document.frames, document.state[1])
        edited = NgBc7().encode(base, replacements, {'variant': BC7_VARIANT})
        return raw[:HEADER.size] + edited[HEADER.size:]
