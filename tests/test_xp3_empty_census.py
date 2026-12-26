# SPDX-License-Identifier: GPL-3.0-only
"""Only a confirmed, empty Hxv4 zlib entry may pass the metadata census."""
from hashlib import sha256
from io import BytesIO
from struct import pack
import zlib

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, MAGIC, NUL_PLAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from test_rewrite_xp3 import chunk


def _sample(monkeypatch, *, envelope=None, adler=1, method=1, offset=950, declared=0,
            family=b'Hxv4', count=1, ordinary=True):
    marker = b'n' * 910
    envelope = zlib.compress(b'') if envelope is None else envelope
    payload, directory = bytearray(marker), bytearray()

    def add(name, flags, n, packed, checksum, codec, pos, size):
        label = name.encode('utf-16-le') + bytes(2)
        info = pack('<IQQH', flags, n, packed, len(name)) + label
        seg = pack('<IQQQ', codec, pos, size, packed if flags else 157)
        fields = chunk(b'adlr', pack('<I', checksum)) + chunk(b'segm', seg) + chunk(b'info', info)
        directory.extend(chunk(b'File', fields))

    add('notice', 0, 910, 910, zlib.adler32(marker), 0, 88, 157)
    monkeypatch.setattr(loc, 'MARKER', sha256(marker).hexdigest())
    monkeypatch.setattr(loc, 'AUTHOR_NOTICES', frozenset((sha256(directory).hexdigest(),)))
    for i in range(count):
        add('empty' + str(i), 0x80000000, declared, len(envelope), adler, method, offset, 0)
        payload.extend(envelope)
    if ordinary:
        add('entry', 0x80000000, 1, 1, zlib.adler32(b'x'), 0, 40 + len(payload), 1)
        payload.extend(b'x')
    if family:
        directory.extend(chunk(family, bytes(14 if family == b'Hxv4' else 40)))
    header = MAGIC + pack('<QI', 23, 0) + pack('<BQQ', 128, 0, 40 + len(payload))
    return header + bytes(payload) + pack('<BQ', 0, len(directory)) + bytes(directory)


def test_confirmed_empty_hxv4_is_census_only(monkeypatch):
    data = _sample(monkeypatch)
    codec = XP3ArchiveCodec()
    assert codec.author_directory(BytesIO(data)) == {
        'family': 'Hxv4', 'members': 2, 'timed': 0, 'fields': 1}
    for variant in (CHAIN_VARIANT, NUL_PLAIN_VARIANT):
        with pytest.raises(GameAssetError):
            codec.inspect(BytesIO(data), {'variant': variant})


@pytest.mark.parametrize('bad', [
    {'envelope': bytes(8)}, {'envelope': zlib.compress(b'')[:-1] + b'\x02'},
    {'envelope': zlib.compress(b'') + b'x'}, {'envelope': zlib.compress(b'x')[:8]},
    {'adler': 2}, {'method': 0}, {'offset': 949}, {'offset': 959}, {'offset': 999999},
    {'declared': 1}, {'family': b'sen:'}, {'family': None}, {'count': 2}, {'ordinary': False},
])
def test_unconfirmed_empty_record_stays_rejected(monkeypatch, bad):
    data = _sample(monkeypatch, **bad)
    assert XP3ArchiveCodec().author_directory(BytesIO(data)) is None
