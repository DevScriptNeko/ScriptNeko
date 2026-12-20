"""Owned GIF pixels: independent LZW, composition and native PNG/APNG roundtrips."""

from dataclasses import replace
from io import BytesIO
from struct import pack
import random

from PIL import Image
import pytest

from plugins.vn_tyrano_electron.gif_png import (
    ChromiumGifPng,
    CONFIG,
    gif,
    read,
    png_chunks,
)
from plugins.vn_tyrano_electron.apng import chunk, SIGNATURE
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def owned(animated=True):
    images = []
    palette = bytes(
        v for n in range(256) for v in ((n * 37) % 256, (n * 71) % 256, (n * 113) % 256)
    )
    for number in range(4 if animated else 1):
        image = Image.new("P", (24, 24), 0)
        image.putpalette(palette)
        if number != 3:
            for y in range(5, 18):
                for x in range(3 + number, 16 + number):
                    image.putpixel((x, y), number + 1)
        images.append(image)
    output = BytesIO()
    options = (
        dict(
            transparency=0, disposal=[1, 2, 3, 2], duration=[100, 120, 140, 160], loop=0
        )
        if animated
        else dict(transparency=0)
    )
    images[0].save(
        output,
        "GIF",
        save_all=animated,
        append_images=images[1:],
        optimize=False,
        **options,
    )
    for image in images:
        image.close()
    return output.getvalue()


@pytest.mark.parametrize("animated", [False, True])
def test_exact_noop_promotion_arbitrary_alpha_followup_and_unselected_views(animated):
    codec = ChromiumGifPng()
    raw = owned(animated)
    doc = codec.decode(raw, CONFIG)
    assert codec.encode(doc, {}, CONFIG) == raw
    assert codec.encode(doc, {f.frame_id: f.png for f in doc.frames}, CONFIG) == raw
    frame = doc.frames[0]
    w, h, p = decode_png_rgba(frame.png)
    pixels = bytes((71, 23, 193, 79)) + p[4:]
    output = codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, pixels)}, CONFIG)
    original, after = read(output)
    assert original == raw and after.frames[0] == pixels
    assert after.frames[1:] == gif(raw).frames[1:] and after.delays == gif(raw).delays
    assert after.plays == gif(raw).plays and output.startswith(SIGNATURE)
    fresh = codec.decode(output, CONFIG)
    assert codec.encode(fresh, {}, CONFIG) == output
    last = fresh.frames[-1]
    w, h, p = decode_png_rgba(last.png)
    p = p[:-4] + bytes((9, 47, 211, 113))
    final = codec.encode(fresh, {last.frame_id: encode_rgba_png(w, h, p)}, CONFIG)
    assert read(final)[1].frames[-1] == p
    if animated:
        assert read(final)[1].frames[0] == pixels


def test_lzw_width_transitions_interlaced_palette_and_clear_codes():
    image = Image.new("P", (97, 83))
    rng = random.Random(814)
    image.putpalette(bytes(v for n in range(256) for v in (n, 255 - n, (n * 53) % 256)))
    image.putdata([rng.randrange(256) for _ in range(97 * 83)])
    output = BytesIO()
    image.save(output, "GIF", interlace=True, optimize=False)
    image.close()
    raw = output.getvalue()
    assert len(gif(raw).frames) == 1
    assert (
        ChromiumGifPng().encode(ChromiumGifPng().decode(raw, CONFIG), {}, CONFIG) == raw
    )


def test_snapshot_dimensions_unknown_extensions_and_native_delay_guards():
    codec = ChromiumGifPng()
    raw = owned()
    doc = codec.decode(raw, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(replace(doc, state={}), {}, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(doc, {"unknown": doc.frames[0].png}, CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(
            doc, {doc.frames[0].frame_id: encode_rgba_png(1, 1, b"\0" * 4)}, CONFIG
        )
    with pytest.raises(GameAssetError):
        gif(raw.replace(b"NETSCAPE2.0", b"UNKNOWN 1.0"))
    at = raw.index(b"!\xf9\4")
    changed = bytearray(raw)
    changed[at + 4 : at + 6] = pack("<H", 1)
    with pytest.raises(GameAssetError):
        gif(bytes(changed))
    changed = bytearray(raw)
    changed[at + 3] |= 2
    with pytest.raises(GameAssetError):
        gif(bytes(changed))


def test_promoted_animation_timing_loop_crc_and_metadata_cannot_drift():
    codec = ChromiumGifPng()
    doc = codec.decode(owned(), CONFIG)
    frame = doc.frames[0]
    w, h, p = decode_png_rgba(frame.png)
    out = codec.encode(
        doc,
        {frame.frame_id: encode_rgba_png(w, h, b"\x11\x22\x33\x44" + p[4:])},
        CONFIG,
    )
    chunks, _ = png_chunks(out)
    for altered in ("timing", "loop", "unknown"):
        parts = []
        once = False
        for kind, data in chunks:
            if kind == b"fcTL" and not once and altered == "timing":
                data = data[:20] + pack(">H", 11) + data[22:]
                once = True
            elif kind == b"acTL" and altered == "loop":
                data = data[:4] + pack(">I", 3)
            parts.append(chunk(kind, data))
            if kind == b"IHDR" and altered == "unknown":
                parts.append(chunk(b"tEXt", b"Owned\0extra"))
        with pytest.raises(GameAssetError):
            codec.decode(SIGNATURE + b"".join(parts), CONFIG)
    bad = bytearray(out)
    bad[-1] ^= 1
    with pytest.raises(GameAssetError):
        codec.decode(bytes(bad), CONFIG)


def test_map_callback_cannot_swap_an_equivalent_pixels_source_envelope():
    from collections.abc import Mapping

    codec = ChromiumGifPng()
    raw = owned(False)
    doc = codec.decode(raw, CONFIG)
    frame = doc.frames[0]
    changed = raw[:-1] + b"!\xfe\5Owned\0;"
    assert gif(changed).frames == gif(raw).frames

    class Swap(Mapping):
        def __len__(self):
            return 1

        def __iter__(self):
            return iter((frame.frame_id,))

        def __getitem__(self, key):
            return frame.png

        def items(self):
            object.__setattr__(doc, "raw", changed)
            return [(frame.frame_id, frame.png)]

    with pytest.raises(GameAssetError):
        codec.encode(doc, Swap(), CONFIG)


def test_uncertain_loop_carry_over_is_not_flattened_silently():
    first = Image.new("P", (8, 8), 0)
    first.putpalette(bytes([0, 0, 0, 255, 20, 30]) + b"\0" * 762)
    second = first.copy()
    first.putpixel((1, 1), 1)
    second.putpixel((6, 6), 1)
    out = BytesIO()
    first.save(
        out,
        "GIF",
        save_all=True,
        append_images=[second],
        transparency=0,
        disposal=1,
        duration=100,
        loop=0,
        optimize=False,
    )
    first.close()
    second.close()
    with pytest.raises(GameAssetError):
        gif(out.getvalue())
