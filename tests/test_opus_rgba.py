# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from contextlib import contextmanager
from struct import pack, pack_into
from random import Random
import sys
import pytest
from scriptneko.sdk import NativePackageContext, GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.opus_rgba import OpusLayout, OpusPhysical, OpusRgbaImage, OpusBundle, UNITY
from plugins.vn_unity_container.somnium2_rgba_image import fields
from plugins.vn_unity_container.native_crunch import CrunchInfo, pack_blocks
from plugins.vn_unity_container.texture_package import VARIANT
from tests.test_rewrite_unity_serialized import texture, fixture as serialized, text
from tests.test_somnium2_rgba_image import fixture as bc_fixture
from tests.test_rewrite_unityfs import fixture as bundle


def crunch(fmt):
    block = pack('<HHI', 0xf800, 0x07e0, 0)
    if fmt == 29:
        block = bytes((255, 0)) + bytes(6) + block
    crn = pack_blocks(CrunchInfo(16, 16, 3, fmt, 123, 456), (block * 16, block * 4, block))
    raw = texture(native_format=fmt, width=16, height=16, pixels=crn, unity_version=UNITY)
    layout = OpusLayout.describe_texture(raw, UNITY, len(raw))
    positions = fields(raw[:layout.pixel_offset], layout)
    result = bytearray(raw)
    pack_into('<i', result, positions.native_format + 4, 3)
    return bytes(result)


def arbitrary_edit(raw):
    codec = OpusRgbaImage()
    config = codec.image_config()
    doc = codec.decode(raw, config)
    assert codec.encode(doc, {}, config) == raw
    first = doc.frames[0]
    target = Random(718).randbytes(first.width * first.height * 4)
    result = codec.encode(doc, {first.frame_id: encode_rgba_png(first.width, first.height, target)}, config)
    fresh = codec.decode(result, config)
    assert decode_png_rgba(fresh.frames[0].png)[2] == target
    assert [f.frame_id for f in fresh.frames] == [f.frame_id for f in doc.frames]
    for before, after in zip(doc.frames[1:], fresh.frames[1:], strict=True):
        assert decode_png_rgba(before.png) == decode_png_rgba(after.png)
    assert OpusLayout.describe_texture(result, UNITY, len(result)).native_format == 4
    return result, target


def test_raw_packed16_and_all_bc_families():
    for fmt in (10, 12, 25):
        arbitrary_edit(bc_fixture(fmt, tail=bytes(16)))
    packed = texture(native_format=2, width=2, height=2,
                     pixels=pack('<4H', 0xffff, 0xf800, 0x0123, 0), unity_version=UNITY)
    arbitrary_edit(packed + bytes(16))
    with pytest.raises(GameAssetError):
        OpusLayout.describe_texture(packed, '2020.3.40f1', len(packed))


def test_bundle_batch_uses_closed_private_snapshot_schema_and_rejects_forgery():
    pixels = texture(unity_version=UNITY) + bytes(16)
    cab, _, _ = serialized([(1, 28, pixels), (2, 49, b'owned opaque')], version=22, unity_version=UNITY)
    raw = bundle([('CAB-owned', cab)], format_version=7, engine=UNITY,
                 metadata_method=3, block_method=3, extra_flags=0x200)
    codec = OpusBundle()
    config = {'variant': codec.variant}
    source = BytesIO(raw)
    index = codec.inspect(source, config)
    captured = []
    @contextmanager
    def output(key):
        sink = BytesIO()
        yield sink
        captured.append((key, sink.getvalue()))
    keys = tuple(m.key for m in index.members)
    codec.read_members(source, index, keys, output, config)
    assert captured == [(keys[0], pixels)]
    private = index.state.groups[0].texture_index.state.asset_index.state
    object.__setattr__(private, 'source_sha256', bytes(32))
    with pytest.raises(GameAssetError):
        codec.read_members(source, index, keys, output, config)


@pytest.mark.skipif(sys.platform != 'win32', reason='Native Crunch helper qualified on Windows x64')
def test_both_crunch_families_preserve_noop_and_mips():
    for fmt in (28, 29):
        arbitrary_edit(crunch(fmt) + bytes(16))


@pytest.mark.skipif(sys.platform != 'win32', reason='Native Crunch helper qualified on Windows x64')
def test_streamed_crunch_and_packed16_native_write_keeps_opaque_records_and_resource_prefix():
    raw_inputs = [crunch(28), crunch(29), texture(native_format=2, width=2, height=2,
                   pixels=pack('<4H', 0xffff, 0xf800, 0x0123, 0), unity_version=UNITY)]
    for raw in raw_inputs:
        layout = OpusLayout.describe_texture(raw, UNITY, len(raw))
        prefix = bytearray(raw[:layout.pixel_offset])
        pack_into('<i', prefix, layout.pixel_offset - 4, 0)
        descriptor = bytes(prefix) + pack('<QI', 3, layout.byte_count) + text('pixels.resS')
        asset, _, start = serialized([(1, 28, descriptor), (2, 49, b'owned opaque')],
                                      version=22, unity_version=UNITY)
        sources = {'owned.assets': BytesIO(asset),
                   'pixels.resS': BytesIO(b'GAP' + raw[layout.pixel_offset:] + b'opaque suffix')}
        config = {'variant': VARIANT, 'unity_version': UNITY,
                  'asset_file': 'owned.assets', 'resource_files': ['pixels.resS']}
        context = NativePackageContext('en', 'pl')
        writer = OpusPhysical()
        index = writer.inspect(sources, config, context=context)
        assert len(index.members) == 1
        projected = BytesIO()
        writer.read_member(sources, index, index.members[0].key, projected, config, context=context)
        updated, target = arbitrary_edit(projected.getvalue())
        outputs = {n: BytesIO() for n in sources}
        writer.rebuild(sources, index, {index.members[0].key: BytesIO(updated)}, outputs, config, context=context)
        assert outputs['pixels.resS'].getvalue().startswith(sources['pixels.resS'].getvalue())
        assert outputs['owned.assets'].getvalue()[start:len(asset)] == asset[start:]
        fresh = writer.inspect(outputs, config, context=context)
        projected = BytesIO()
        writer.read_member(outputs, fresh, fresh.members[0].key, projected, config, context=context)
        codec = OpusRgbaImage()
        assert decode_png_rgba(codec.decode(projected.getvalue(), codec.image_config()).frames[0].png)[2] == target
