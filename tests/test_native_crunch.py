# SPDX-License-Identifier: GPL-3.0-only
"""Own synthetic textures only; exercises the pinned optional native bridge."""

import sys
from pathlib import Path
import pytest

from plugins.vn_unity_container import native_crunch as crunch
from scriptneko.sdk import GameAssetError, decode_bc3_rgba
from plugins.vn_unity_container.bc1 import decode_bc1

available = (
    sys.platform == "win32"
    and (Path(crunch.__file__).parent / "native/scriptneko_crunch.dll").is_file()
)


@pytest.mark.skipif(not available, reason="Optional qualified Windows Crunch helper")
@pytest.mark.parametrize("fmt", (28, 29))
def test_synthetic_uniform_mip_chain_and_userdata_survive(fmt):
    from struct import pack

    info = crunch.CrunchInfo(16, 16, 2, fmt, 12, 34)
    colors = (bytes((255, 0, 0, 255)) * 256, bytes((0, 0, 255, 255)) * 64)
    alpha = (b"\xff\0" + bytes(6)) if fmt == 29 else b""
    levels = (
        (alpha + pack("<HHI", 0xF800, 0, 0)) * 16,
        (alpha + pack("<HHI", 0x001F, 0, 0)) * 4,
    )
    encoded = crunch.pack_blocks(info, levels)
    after, blocks = crunch.unpack(encoded)
    assert after == info
    decoder = decode_bc1 if fmt == 28 else decode_bc3_rgba
    assert (
        tuple(decoder(raw, w, h) for raw, (w, h) in zip(blocks, info.geometry()))
        == colors
    )
    broken = bytearray(encoded)
    broken[-1] ^= 1
    with pytest.raises(GameAssetError):
        crunch.unpack(bytes(broken))


def test_invalid_geometry_and_missing_mips_rejected():
    with pytest.raises(GameAssetError):
        crunch.CrunchInfo(8192, 8192, 1, 29).geometry()
    with pytest.raises(GameAssetError):
        crunch.pack_blocks(crunch.CrunchInfo(16, 16, 2, 29), (b"0" * 1024,))


@pytest.mark.skipif(not available, reason="Optional qualified Windows Crunch helper")
@pytest.mark.parametrize("fmt", (28, 29))
def test_exact_native_block_import_and_palette_edit_preserve_other_mips(fmt):
    from io import BytesIO
    from struct import pack
    from PIL import Image
    from plugins.vn_unity_container.crunch_image import NativeCrunchImage, VARIANT

    # Owned red/blue blocks, alternating native color selectors, opaque alpha.
    color = pack("<HHI", 0xF800, 0x001F, 0x11111111)
    block = (b"\xff\0" + bytes(6) + color) if fmt == 29 else color
    info = crunch.CrunchInfo(8, 8, 2, fmt, 22, 44)
    levels = (block * 4, block)
    raw = crunch.pack_blocks(info, levels)
    assert crunch.unpack(raw) == (info, levels)
    c = NativeCrunchImage()
    cfg = {"variant": VARIANT}
    doc = c.decode(raw, cfg)
    assert c.encode(doc, {}, cfg) == raw
    frame = doc.frames[0]
    with Image.open(BytesIO(frame.png)) as source:
        image = source.convert("RGBA")
        wanted = image.getpixel((1, 0))
        assert image.getpixel((0, 0)) != wanted
        image.putpixel((0, 0), wanted)
        png = BytesIO()
        image.save(png, format="PNG")
    changed = c.encode(doc, {frame.frame_id: png.getvalue()}, cfg)
    fresh = c.decode(changed, cfg)
    with Image.open(BytesIO(fresh.frames[0].png)) as image:
        assert image.getpixel((0, 0)) == wanted
    assert fresh.frames[1] == doc.frames[1]
    assert crunch.unpack(changed)[1][1] == levels[1]
