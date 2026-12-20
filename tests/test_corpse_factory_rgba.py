# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from hashlib import sha256
from struct import pack, pack_into
import pytest
from scriptneko.sdk import NativePackageContext, GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.corpse_factory_rgba import CorpseFactoryRgbaImage, CorpseFactoryPhysical, CorpseFactoryLayout, UNITY
from plugins.vn_unity_container.texture_package import VARIANT
from tests.test_rewrite_unity_serialized import texture, fixture as serialized, text
from plugins.vn_unity_container.corpse_factory_graphics_package import CorpseFactoryGraphicsPackage, VARIANT as GRAPHICS
from plugins.vn_unity_container.somnium2_rgba_package import Somnium2RgbaPackage


class OwnedGraphics(CorpseFactoryGraphicsPackage):
    def __init__(self):
        self.cancellation = None
        self.groups = ({'name': 'owned.assets', 'kind': 'physical', 'files': ['owned.assets'],
                        'config': {'variant': VARIANT, 'unity_version': UNITY,
                                   'asset_file': 'owned.assets', 'resource_files': []}},)
        self.readonly = (('owned.player', sha256(b'owned player').hexdigest()),)
        self.required = frozenset(('owned.assets', 'owned.player'))
        self.children = (CorpseFactoryPhysical(),)
    def assemble(self, indices, readonly, context):
        return Somnium2RgbaPackage.assemble(self, indices, readonly, context)


def test_both_reviewed_ui_dependencies_are_required_and_fingerprint_checked():
    raw = texture(native_format=4, unity_version=UNITY) + bytes(16)
    asset, _, _ = serialized([(1, 28, raw)], version=22, unity_version=UNITY)
    names = ('CORPSE FACTORY_Data/Managed/UnityEngine.UI.dll',
             'CORPSE FACTORY_Data/Managed/Unity.TextMeshPro.dll')
    values = {n: b'owned inert UI metadata ' + bytes((i,)) for i, n in enumerate(names)}
    def inputs():
        return {'owned.assets': BytesIO(asset), 'owned.player': BytesIO(b'owned player'),
                **{n: BytesIO(v) for n, v in values.items()}}
    codec = OwnedGraphics()
    codec.readonly += tuple((n, sha256(values[n]).hexdigest()) for n in names)
    codec.required |= frozenset(names)
    context = NativePackageContext('en', 'pl')
    config = {'variant': GRAPHICS}
    assert len(codec.inspect(inputs(), config, context=context).state.readonly) == 3
    for name in names:
        missing = inputs(); del missing[name]
        with pytest.raises(GameAssetError):
            codec.inspect(missing, config, context=context)
        changed = inputs(); changed[name] = BytesIO(b'changed inert metadata')
        with pytest.raises(GameAssetError):
            codec.inspect(changed, config, context=context)


def test_raw_masks_rgb24_and_both_bc_families_keep_noop_and_exact_edits():
    codec = CorpseFactoryRgbaImage()
    fixtures = [(fmt, texture(native_format=fmt, unity_version=UNITY)) for fmt in (1, 3, 4)]
    fixtures += [(10, texture(native_format=10, width=4, height=4, pixels=pack('<HHI', 0xf800, 0x07e0, 0), unity_version=UNITY)),
                 (12, texture(native_format=12, width=4, height=4, pixels=bytes((255, 0)) + bytes(6) + pack('<HHI', 0xf800, 0x07e0, 0), unity_version=UNITY))]
    for fmt, raw in fixtures:
        raw += bytes(16)
        doc = codec.decode(raw, codec.image_config())
        assert codec.encode(doc, {}, codec.image_config()) == raw
        frame = doc.frames[0]
        w, h, pixels = decode_png_rgba(frame.png)
        target = bytearray(pixels)
        if fmt == 1:
            target[3] ^= 1
        elif fmt == 3:
            target[0] ^= 1
        else:
            target[0] ^= 1
            target[3] ^= 1
        changed = codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(target))}, codec.image_config())
        fresh = codec.decode(changed, codec.image_config())
        assert decode_png_rgba(fresh.frames[0].png)[2] == target
        if fmt in (10, 12):
            assert CorpseFactoryLayout.describe_texture(changed, UNITY, len(changed)).native_format == 4
    with pytest.raises(GameAssetError):
        CorpseFactoryLayout.describe_texture(fixtures[0][1], '2019.3.6f1', len(fixtures[0][1]))


def test_uint64_stream_extent_writer_preserves_original_pixels_and_opaque_objects():
    pixels = pack('<HHI', 0xf800, 0x07e0, 0)
    raw = texture(native_format=10, width=4, height=4, pixels=pixels, unity_version=UNITY)
    layout = CorpseFactoryLayout.describe_texture(raw, UNITY, len(raw))
    prefix = bytearray(raw[:layout.pixel_offset])
    pack_into('<i', prefix, layout.pixel_offset - 4, 0)
    descriptor = bytes(prefix) + pack('<QI', 3, len(pixels)) + text('owned.resS')
    asset, _, start = serialized([(1, 28, descriptor), (2, 49, b'owned opaque')], version=22, unity_version=UNITY)
    sources = {'owned.assets': BytesIO(asset), 'owned.resS': BytesIO(b'GAP' + pixels + b'opaque suffix')}
    config = {'variant': VARIANT, 'unity_version': UNITY, 'asset_file': 'owned.assets', 'resource_files': ['owned.resS']}
    context = NativePackageContext('en', 'pl')
    writer = CorpseFactoryPhysical()
    index = writer.inspect(sources, config, context=context)
    projected = BytesIO()
    writer.read_member(sources, index, index.members[0].key, projected, config, context=context)
    image = CorpseFactoryRgbaImage()
    document = image.decode(projected.getvalue(), image.image_config())
    frame = document.frames[0]
    target = bytes((31, 79, 137, 193)) * 16
    updated = image.encode(document, {frame.frame_id: encode_rgba_png(4, 4, target)}, image.image_config())
    outputs = {n: BytesIO() for n in sources}
    writer.rebuild(sources, index, {index.members[0].key: BytesIO(updated)}, outputs, config, context=context)
    assert outputs['owned.assets'].getvalue()[start:len(asset)] == asset[start:]
    assert outputs['owned.resS'].getvalue().startswith(sources['owned.resS'].getvalue())
    fresh = writer.inspect(outputs, config, context=context)
    projected = BytesIO()
    writer.read_member(outputs, fresh, fresh.members[0].key, projected, config, context=context)
    assert decode_png_rgba(image.decode(projected.getvalue(), image.image_config()).frames[0].png)[2] == target


def test_complete_graph_layer_byte_exact_noop_readonly_gate_and_native_fresh_edit():
    raw = texture(native_format=10, width=4, height=4,
                  pixels=pack('<HHI', 0xf800, 0x07e0, 0), unity_version=UNITY) + bytes(16)
    asset, _, start = serialized([(1, 28, raw), (2, 49, b'owned opaque')], version=22, unity_version=UNITY)
    sources = {'owned.assets': BytesIO(asset), 'owned.player': BytesIO(b'owned player')}
    codec = OwnedGraphics()
    config = {'variant': GRAPHICS}
    context = NativePackageContext('en', 'pl')
    index = codec.inspect(sources, config, context=context)
    noop = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {}, noop, config, context=context)
    assert {n: o.getvalue() for n, o in noop.items()} == {n: s.getvalue() for n, s in sources.items()}
    projected = BytesIO()
    codec.read_member(sources, index, index.members[0].key, projected, config, context=context)
    image = CorpseFactoryRgbaImage()
    document = image.decode(projected.getvalue(), image.image_config())
    target = bytes((31, 79, 137, 193)) * 16
    changed = image.encode(document, {document.frames[0].frame_id: encode_rgba_png(4, 4, target)}, image.image_config())
    outputs = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {index.members[0].key: BytesIO(changed)}, outputs, config, context=context)
    fresh = codec.inspect(outputs, config, context=context)
    projected = BytesIO()
    codec.read_member(outputs, fresh, fresh.members[0].key, projected, config, context=context)
    assert decode_png_rgba(image.decode(projected.getvalue(), image.image_config()).frames[0].png)[2] == target
    assert outputs['owned.assets'].getvalue()[start:len(asset)] == asset[start:]
    with pytest.raises(GameAssetError):
        codec.inspect(dict(sources, **{'owned.player': BytesIO(b'wrong player')}), config, context=context)
