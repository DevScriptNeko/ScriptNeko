# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from random import Random
from struct import pack, pack_into, unpack_from
from hashlib import sha256
import pytest
from scriptneko.sdk import GameAssetError, encode_rgba_png, decode_png_rgba
from plugins.vn_gamemaker_txtr.growing_archive import GrowingArchive8, VARIANT
from plugins.vn_gamemaker_txtr.growing_image import GrowingPNG, VARIANT as IMAGE
from plugins.vn_gamemaker_txtr.prefix_archive import FixedPrefixArchive8, VARIANT8


def fixture():
    raw = bytearray(b'FORM' + bytes(4))
    def chunk(tag, body):
        start = len(raw); raw.extend(tag + pack('<I', len(body)) + body); return start
    gen = bytearray(60); gen[1] = 15; pack_into('<4I', gen, 44, 1, 0, 0, 505)
    chunk(b'GEN8', gen)
    snd = chunk(b'SOND', pack('<II', 1, len(raw) + 16) + bytes(36))
    string_base = len(raw) + 8
    values = ('ownedSound', '.wav', 'owned.wav'); body = bytearray(pack('<I', 3) + bytes(12)); refs = []
    for ordinal, value in enumerate(values):
        encoded = value.encode(); pointer = string_base + len(body); refs.append(pointer + 4)
        pack_into('<I', body, 4 + ordinal * 4, pointer); body.extend(pack('<I', len(encoded)) + encoded + b'\0')
    chunk(b'STRG', body)
    pack_into('<5I2f2i', raw, snd + 16, refs[0], 0x65, refs[1], refs[2], 0, 1.0, 1.0, 0, 1)
    start = len(raw); base = start + 8; count = 3; body = bytearray(pack('<I', count) + bytes(count * 12)); pngs = []
    for ordinal in range(count):
        descriptor = base + 4 + count * 4 + ordinal * 8
        pack_into('<I', body, 4 + ordinal * 4, descriptor)
        body.extend(bytes((-(base + len(body))) % 128)); at = base + len(body)
        png = encode_rgba_png(16, 16, bytes((ordinal * 70, 50, 90, 255)) * 256); pngs.append(png)
        pack_into('<II', body, descriptor - base, 0, at); body.extend(png)
    body.extend(bytes((-(base + len(body))) % 4)); chunk(b'TXTR', body)
    audio_base = len(raw) + 8; audio = bytearray(pack('<I', 2) + bytes(8)); waves = (b'owned wave bytes one', b'owned wave bytes two')
    for ordinal, wave in enumerate(waves):
        audio.extend(bytes((-(audio_base + len(audio))) % 4)); at = audio_base + len(audio)
        pack_into('<I', audio, 4 + ordinal * 4, at); audio.extend(pack('<I', len(wave)) + wave)
    chunk(b'AUDO', audio); pack_into('<I', raw, 4, len(raw) - 8)
    return bytes(raw), pngs, waves


def test_png_growth_exact_arbitrary_colour_and_archive_audio_relocation():
    raw, pngs, waves = fixture(); codec = GrowingArchive8(); config = {'variant': VARIANT}
    source = BytesIO(raw); index = codec.inspect(source, config)
    noop = BytesIO(); codec.rebuild(source, index, {}, noop, config); assert noop.getvalue() == raw
    image = GrowingPNG(); targets = {}; desired = {}
    for ordinal in (0, 2):
        doc = image.decode(pngs[ordinal], {'variant': IMAGE}); frame = doc.frames[0]
        pixels = Random(ordinal + 10).randbytes(16 * 16 * 4); desired[ordinal] = pixels
        changed = image.encode(doc, {frame.frame_id: encode_rgba_png(16, 16, pixels)}, {'variant': IMAGE})
        assert len(changed) > len(pngs[ordinal]); targets[index.members[ordinal].key] = BytesIO(changed)
    output = BytesIO(); codec.rebuild(source, index, targets, output, config); result = output.getvalue()
    assert len(result) > len(raw); fresh = codec.inspect(BytesIO(result), config)
    assert fresh.members[0].state.start > fresh.members[1].state.start  # Ordinals do not follow payload append order.
    for ordinal, member in enumerate(fresh.members):
        target = BytesIO(); codec.read_member(BytesIO(result), fresh, member.key, target, config)
        if ordinal in desired:assert decode_png_rgba(target.getvalue())[2] == desired[ordinal]
        else:assert target.getvalue() == pngs[ordinal]
    old_audio, new_audio = index.state.chunks[-1], fresh.state.chunks[-1]
    delta = new_audio[1] - old_audio[1]; assert delta > 0 and delta % 4 == 0
    old_entries = codec.audo(BytesIO(raw), old_audio, len(raw)); new_entries = codec.audo(BytesIO(result), new_audio, len(result))
    for ordinal, ((before, size), (after, newsize)) in enumerate(zip(old_entries, new_entries, strict=True)):
        assert (after, newsize) == (before + delta, size)
        assert raw[before + 4:before + 4 + size] == result[after + 4:after + 4 + size] == waves[ordinal]
    allowed = set(range(4, 8)) | set(range(index.state.chunks[-2][1] + 4, index.state.chunks[-2][1] + 8))
    count = len(index.members); table = index.state.chunks[-2][2] + 4 + count * 4
    for ordinal in (0, 2):allowed.update(range(table + ordinal * 8 + 4, table + ordinal * 8 + 8))
    assert all(raw[i] == result[i] for i in range(old_audio[1]) if i not in allowed)
    assert source.getvalue() == raw
    with pytest.raises(GameAssetError):FixedPrefixArchive8().inspect(BytesIO(result), {'variant': VARIANT8})


def test_growth_rejects_unqualified_sound_ids_bad_audio_extent_and_wrong_geometry():
    raw, pngs, _ = fixture(); codec = GrowingArchive8(); cfg = {'variant': VARIANT}; idx = codec.inspect(BytesIO(raw), cfg)
    sound = next(c for c in idx.state.chunks if c[0] == 'SOND'); bad = bytearray(raw); pack_into('<i', bad, sound[2] + 8 + 32, 999)
    with pytest.raises(GameAssetError):codec.inspect(BytesIO(bad), cfg)
    audio = idx.state.chunks[-1]; bad = bytearray(raw); pack_into('<I', bad, audio[2] + 4, audio[2])
    with pytest.raises(GameAssetError):codec.inspect(BytesIO(bad), cfg)
    out = BytesIO()
    with pytest.raises(GameAssetError):codec.rebuild(BytesIO(raw), idx, {'texture-0': BytesIO(encode_rgba_png(1, 1, bytes(4)))}, out, cfg)
    assert not out.getvalue()
