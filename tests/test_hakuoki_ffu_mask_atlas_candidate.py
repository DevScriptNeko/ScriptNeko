"""Owned font bytes; tests never embed or execute a game font."""
from dataclasses import replace
from io import BytesIO
from struct import pack_into
from hashlib import sha256

from PIL import Image
import pytest

from plugins.vn_hakuoki_ffu.font_mask_atlas import FontMaskAtlas, VARIANT, png
from scriptneko.sdk import GameAssetError
from scriptneko.sdk import CodecRef, GameAssetRule, GameSource, GameProfile, NativePackageContext, SingleFileArchiveCodec
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.formats import FormatRegistry

CFG = {'variant': VARIANT}


def fixture(order='<', palette=False):
    table = 1064 if palette else 32
    metrics = table+12
    payload = metrics+24
    raw = bytearray(payload+9)
    raw[:2] = b'UF' if order == '<' else b'FU'
    pack_into(order+'HI', raw, 2, 1, 3)
    raw[8:16] = bytes((3, 1, 2, 1 if order == '<' else 2, 1, 0, 0, int(palette)))
    pack_into(order+'IIII', raw, 16, len(raw), table, metrics, payload)
    if palette:
        raw[32:table] = bytes((i % 256 for i in range(table-32)))
    pack_into(order+'III', raw, table, 65, 68, 0)
    for n, (advance, height, length, offset) in enumerate(((3, 2, 5, 0), (6, 1, 4, 5), (1, 2, 5, 0))):
        raw[metrics+8*n:metrics+8*n+2] = bytes((advance, height))
        pack_into(order+'HI', raw, metrics+8*n+2, length, offset)
    raw[payload:] = bytes.fromhex('01234567ab89abcdef')
    return bytes(raw)+b'OWNED OPAQUE FOOTER', payload


def edit_page(frame, changes):
    with Image.open(BytesIO(frame.png)) as source:
        with source.convert('RGBA') as image:
            for xy, value in changes.items():
                image.putpixel(xy, value)
            return png(image)


@pytest.mark.parametrize('order', ['<', '>'])
@pytest.mark.parametrize('palette', [False, True])
def test_native_nibble_order_aliases_row_remainder_and_opaque_metadata(order, palette):
    codec = FontMaskAtlas()
    raw, payload = fixture(order, palette)
    document = codec.decode(raw, CFG)
    assert len(document.frames) == 1
    with Image.open(BytesIO(document.frames[0].png)) as image:
        assert [image.getpixel((x, 0)) for x in range(4)] == [(17*i,)*3+(255,) for i in range(4)]
        assert [image.getpixel((x, 1))[0] for x in range(4)] == [68, 85, 102, 119]
        assert image.getpixel((4, 0)) == (136, 136, 136, 255)
        assert image.getpixel((12, 0)) == (0, 0, 0, 0)
    assert codec.encode(document, {}, CFG) == raw
    assert codec.encode(document, {'mask-001': document.frames[0].png}, CFG) == raw
    target = edit_page(document.frames[0], {(0, 0): (255, 255, 255, 255)})
    edited = codec.encode(document, {'mask-001': target}, CFG)
    assert edited == raw[:payload]+b'\xf1'+raw[payload+1:]
    assert codec.decode(edited, CFG).frames[0].png == target
    assert edited[payload+4] == 0xab  # non-row remainder, not editable pixels


@pytest.mark.parametrize('xy,value,code', [
    ((0, 0), (1, 1, 1, 255), 'palette'),
    ((0, 0), (17, 0, 17, 255), 'palette'),
    ((0, 0), (17, 17, 17, 0), 'palette'),
    ((30, 0), (255, 255, 255, 255), 'padding'),
    ((30, 0), (17, 17, 17, 0), 'padding'),
])
def test_nonrepresentable_pixels_and_unused_space_refused(xy, value, code):
    codec = FontMaskAtlas()
    raw, _ = fixture()
    document = codec.decode(raw, CFG)
    with pytest.raises(GameAssetError) as error:
        codec.encode(document, {'mask-001': edit_page(document.frames[0], {xy: value})}, CFG)
    assert error.value.code == code


def test_unknown_frames_forged_snapshots_and_overlapping_native_ranges_refused():
    codec = FontMaskAtlas()
    raw, _ = fixture()
    document = codec.decode(raw, CFG)
    with pytest.raises(GameAssetError):
        codec.encode(document, {'unknown': document.frames[0].png}, CFG)
    with pytest.raises(GameAssetError):
        codec.encode(replace(document, frames=(replace(document.frames[0], frame_id='forged'),)), {}, CFG)
    broken = bytearray(raw)
    pack_into('<I', broken, 44+8+4, 1)  # second metric overlaps first glyph
    with pytest.raises(GameAssetError) as error:
        codec.decode(bytes(broken), CFG)
    assert error.value.code == 'alias'


def test_actual_sdk_native_font_export_keeps_exact_selected_and_unchanged_pixels(tmp_path):
    codec = FontMaskAtlas()
    raw, payload = fixture()
    registry = GameAssetRegistry()
    archive = SingleFileArchiveCodec('owned:font-source')
    registry.register_archive_codec(archive)
    registry.register_image_codec(codec)
    source = GameSource('font.ffu', CodecRef(archive.codec_id, archive.version, {'member_name': 'font.ffu'}),
        (GameAssetRule('font.ffu', 'image', CodecRef(codec.codec_id, codec.version, CFG)),), sha256(raw).hexdigest())
    profile = GameProfile('owned:font-atlas', '1.0.0', 'Owned', 'Owned', 'Owned', (source,))
    formats = FormatRegistry()
    workspace = create_workspace({'font.ffu': BytesIO(raw)}, profile, tmp_path/'work', registry,
        formats, context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
    no = export_workspace(workspace.root, tmp_path/'noop', registry, formats, reserve_bytes=0)
    assert (no.root/'font.ffu').read_bytes() == raw
    document = codec.decode(raw, CFG)
    target = edit_page(document.frames[0], {(0, 0): (255, 255, 255, 255)})
    path = workspace.manifest['assets'][0]['frames'][0]['image_path']
    out = export_workspace(workspace.root, tmp_path/'edited', registry, formats,
        image_replacements={path: target}, reserve_bytes=0)
    built = (out.root/'font.ffu').read_bytes()
    assert built == raw[:payload]+b'\xf1'+raw[payload+1:]
    assert codec.decode(built, CFG).frames[0].png == target
