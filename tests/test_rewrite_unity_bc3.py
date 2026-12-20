# SPDX-License-Identifier: GPL-3.0-only
"""Owned exact2017.4.36f1 DXT5 object/package/bundle native and ordinary host checks."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO, FileIO
from pathlib import Path
import struct
import tempfile
import unittest

from scriptneko.sdk import (GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png,
    decode_bc3_rgba, GameProfile, GameSource, GameAssetRule, CodecRef)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from plugins.vn_unity_container.texture_bc3 import Bc3TextureCodec, VARIANT as IMAGE, UNITY, describe
from plugins.vn_unity_container.bc3_package import Bc3SerializedPackageCodec, VARIANT as PACKAGE
from plugins.vn_unity_container.bc3_bundle import Bc3UnityTextureBundleCodec, VARIANT as BUNDLE
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as RAW
from plugins.vn_unity_container.bundle_textures import UnityTextureBundleCodec, VARIANT as OLD_BUNDLE
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT as PLAIN
from test_rewrite_unity_serialized import fixture as serialized, text
from test_rewrite_unity_native_bundle import bundle

CONFIG = {'variant': IMAGE, 'unity_version': UNITY}
OWNED_COVERAGE = {'actual_Unity_FileIO_native_host_delta': False}


def blocks(width, height, level=0):
    result = bytearray()
    for ordinal in range(((width + 3) // 4) * ((height + 3) // 4)):
        colors = sum(((row + column + level + ordinal) % 4) << (2 * (row * 4 + column))
                     for row in range(4) for column in range(4))
        result.extend(b'\xff\0' + bytes(6) + struct.pack('<HHI', 0xF800, 0x07E0, colors))
    return bytes(result)


def texture(width=5, height=7, mips=1, *, streamed=False, resource='pixels.resS', offset=3):
    body = b''.join(blocks(max(1, width >> level), max(1, height >> level), level) for level in range(mips))
    header = text('Owned Unity BC3') + struct.pack('<iB', -1, 0)
    header += bytes(-len(header) % 4)
    header += struct.pack('<5i', width, height, len(body), 12, mips) + b'\0'
    header += bytes(-len(header) % 4)
    # Exact2017.4 has no2018.2 streaming-priority field.
    header += struct.pack('<2i', 1, 2) + bytes(32) + struct.pack('<i', 0 if streamed else len(body))
    return header + (struct.pack('<II', offset, len(body)) + text(resource) if streamed else body), body


def edit(document, frame_number=0):
    frame = document.frames[frame_number]
    width, height, rgba = decode_png_rgba(frame.png)
    palette = (b'\xff\0\0\xff', b'\0\xff\0\xff')
    pixel = next(color for color in palette if color != rgba[:4])
    expected = pixel + rgba[4:]
    return frame.frame_id, encode_rgba_png(width, height, expected), expected


def native_bundle(mips=2, *, streamed=True):
    projected, body = texture(mips=mips, streamed=streamed)
    asset, _records, _start = serialized([(17, 28, projected), (18, 49, b'Owned opaque native object')], unity_version=UNITY)
    resource = b'GAP' + body + b'OWNED-OPAQUE-RESS-TAIL'
    return bundle([('CAB-owned', asset), ('pixels.resS', resource), ('opaque', b'Owned untouched node')],
                  method=0, version=6, engine=UNITY), asset, resource


class UnityBC3Tests(unittest.TestCase):
    def test_every_mip_odd_1D_native_orientation_noop_equal_and_semantic_equal(self):
        codec = Bc3TextureCodec()
        for width, height, mips in ((5, 7, 3), (1, 9, 4), (9, 1, 4), (4, 4, 1)):
            raw, body = texture(width, height, mips)
            doc = codec.decode(raw, CONFIG)
            cursor = 0
            self.assertEqual(len(doc.frames), mips)
            for level, frame in enumerate(doc.frames):
                w, h = max(1, width >> level), max(1, height >> level)
                size = ((w + 3) // 4) * ((h + 3) // 4) * 16
                rgba = decode_bc3_rgba(body[cursor:cursor + size], w, h)
                top_left = b''.join(rgba[row * w * 4:(row + 1) * w * 4] for row in range(h - 1, -1, -1))
                self.assertEqual(decode_png_rgba(frame.png), (w, h, top_left))
                cursor += size
            self.assertEqual(codec.encode(doc, {}, CONFIG), raw)
            self.assertEqual(codec.encode(doc, {frame.frame_id: frame.png for frame in doc.frames}, CONFIG), raw)
            semantic = {frame.frame_id: encode_rgba_png(*decode_png_rgba(frame.png)) for frame in doc.frames}
            self.assertEqual(codec.encode(doc, semantic, CONFIG), raw)

    def test_independent_mips_positive_native_metadata_endpoints_padding(self):
        codec = Bc3TextureCodec()
        raw, _body = texture(mips=3)
        doc = codec.decode(raw, CONFIG)
        targets, expected = {}, {}
        for number, frame in enumerate(doc.frames):
            key, png, rgba = edit(doc, number)
            targets[key], expected[key] = png, rgba
        changed = codec.encode(doc, targets, CONFIG)
        fresh = codec.decode(changed, CONFIG)
        self.assertEqual(changed[:doc.state.layout.pixel_offset], raw[:doc.state.layout.pixel_offset])
        for frame in fresh.frames:
            self.assertEqual(decode_png_rgba(frame.png)[2], expected[frame.frame_id])
        # Only selectors can differ. All endpoints across every full/padded block are exact.
        for offset in range(doc.state.layout.pixel_offset, len(raw), 16):
            self.assertEqual(changed[offset:offset + 2], raw[offset:offset + 2])
            self.assertEqual(changed[offset + 8:offset + 12], raw[offset + 8:offset + 12])
        self.assertEqual(len(changed), len(raw))

    def test_selected_mip_does_not_regenerate_or_change_other_mips(self):
        codec = Bc3TextureCodec()
        raw, _body = texture(mips=3)
        doc = codec.decode(raw, CONFIG)
        key, png, rgba = edit(doc, 1)
        changed = codec.encode(doc, {key: png}, CONFIG)
        fresh = codec.decode(changed, CONFIG)
        for old, new in zip(doc.frames, fresh.frames, strict=True):
            expected = rgba if old.frame_id == key else decode_png_rgba(old.png)[2]
            self.assertEqual(decode_png_rgba(new.png)[2], expected)

    def test_nonrepresentable_wrong_geometry_and_wrong_native_version_refuse(self):
        codec = Bc3TextureCodec()
        raw, _ = texture()
        doc = codec.decode(raw, CONFIG)
        frame = doc.frames[0]
        for png, code in ((encode_rgba_png(5, 7, b'\x01\x02\x03\xff' * 35), 'representability'),
                          (encode_rgba_png(1, 1, b'\0\0\0\xff'), 'geometry')):
            with self.assertRaises(GameAssetError) as raised:
                codec.encode(doc, {frame.frame_id: png}, CONFIG)
            self.assertEqual(raised.exception.code, code)
        for config in ({'variant': IMAGE, 'unity_version': '2018.4.9f1'}, {'variant': RAW, 'unity_version': UNITY}, {}):
            with self.assertRaises(GameAssetError):
                codec.decode(raw, config)

    def test_format12_cannot_silently_widen_old_raw_route(self):
        raw, _ = texture()
        with self.assertRaises(GameAssetError):
            RawTextureCodec().decode(raw, {'variant': RAW, 'unity_version': UNITY})
        # Existing raw parser accepts the same independently constructed2017 metadata
        # when genuine native format4/byte-count/pixels are supplied.
        layout = describe(raw[:73728], UNITY, len(raw))
        header = bytearray(raw[:layout.pixel_offset])
        name_end = 4 + len('Owned Unity BC3')
        first = (name_end + 3) // 4 * 4 + 8
        # Width/height/complete/format/mips start after name +fallback/readable+align.
        struct.pack_into('<i', header, first + 8, 5 * 7 * 4)
        struct.pack_into('<i', header, first + 12, 4)
        struct.pack_into('<i', header, len(header) - 4, 5 * 7 * 4)
        native = bytes(header) + bytes(5 * 7 * 4)
        self.assertEqual(len(RawTextureCodec().decode(native, {'variant': RAW, 'unity_version': UNITY}).frames), 1)

    def test_snapshot_missing_state_frame_and_lookup_refuse(self):
        raw, _ = texture()
        codec = Bc3TextureCodec()
        for field in ('layout', 'views'):
            doc = codec.decode(raw, CONFIG)
            object.__delattr__(doc.state, field)
            with self.assertRaises(GameAssetError) as raised:
                codec.encode(doc, {}, CONFIG)
            self.assertEqual(raised.exception.code, 'snapshot')
        for field in ('native_width', 'offset'):
            doc = codec.decode(raw, CONFIG)
            object.__delattr__(doc.frames[0].state, field)
            with self.assertRaises(GameAssetError):
                codec.encode(doc, {}, CONFIG)
        doc = codec.decode(raw, CONFIG)
        object.__delattr__(doc.state.layout, 'prefix')
        with self.assertRaises(GameAssetError):
            codec.encode(doc, {}, CONFIG)

    def test_config_target_callbacks_cannot_redirect_captured_native(self):
        raw, _ = texture(mips=2)
        codec = Bc3TextureCodec()
        doc = codec.decode(raw, CONFIG)
        key, png, expected = edit(doc, 1)
        class Mutate(dict):
            def items(self):
                object.__setattr__(doc, 'raw', b'foreign')
                return super().items()
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(doc, {key: png}, Mutate(CONFIG))
        self.assertEqual(raised.exception.code, 'snapshot')
        doc = codec.decode(raw, CONFIG)
        class Target(Mapping):
            def __len__(self):
                return 1
            def __iter__(self):
                return iter((key,))
            def __getitem__(self, _key):
                object.__setattr__(doc.frames[1].state, 'level', 0)
                return png
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(doc, Target(), CONFIG)
        self.assertEqual(raised.exception.code, 'snapshot')

    def test_streamed_package_exact_noop_equal_edit_and_resources_opaque(self):
        raw, body = texture(mips=3, streamed=True)
        asset, _, _ = serialized([(7, 28, raw), (8, 49, b'Owned opaque object')], unity_version=UNITY)
        resource = b'GAP' + body + b'OPAQUE-RESS'
        codec, context = Bc3SerializedPackageCodec(), NativePackageContext('und', 'und')
        config = {'variant': PACKAGE, 'unity_version': UNITY, 'asset_file': 'owned.assets', 'resource_files': ['pixels.resS']}
        sources = {'owned.assets': BytesIO(asset), 'pixels.resS': BytesIO(resource)}
        index = codec.inspect(sources, config, context=context)
        self.assertEqual(len(index.members), 1)
        output = BytesIO()
        codec.read_member(sources, index, index.members[0].key, output, config, context=context)
        projected = output.getvalue()
        image = Bc3TextureCodec()
        document = image.decode(projected, CONFIG)
        key, png, rgba = edit(document, 1)
        changed = image.encode(document, {key: png}, CONFIG)
        for replacements in ({}, {index.members[0].key: BytesIO(projected)}):
            outputs = {name: BytesIO() for name in sources}
            codec.rebuild(sources, index, replacements, outputs, config, context=context)
            self.assertEqual(outputs['owned.assets'].getvalue(), asset)
            self.assertEqual(outputs['pixels.resS'].getvalue(), resource)
        outputs = {name: BytesIO() for name in sources}
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(sources, index, {index.members[0].key: BytesIO(changed)}, outputs, config, context=context)
        self.assertEqual(raised.exception.code, 'stream_write_unsupported')
        self.assertTrue(all(out.getvalue() == b'' for out in outputs.values()))

    def test_bundle_fresh_graph_noop_equal_edit_and_opaque_old_block(self):
        raw, _asset, _resource = native_bundle()
        codec, config = Bc3UnityTextureBundleCodec(), {'variant': BUNDLE}
        index = codec.inspect(BytesIO(raw), config)
        self.assertEqual(len(index.members), 1)
        self.assertEqual(len(UnityTextureBundleCodec().inspect(BytesIO(raw), {'variant': OLD_BUNDLE}).members), 0)
        output = BytesIO()
        codec.read_member(BytesIO(raw), index, index.members[0].key, output, config)
        projected = output.getvalue()
        image, document = Bc3TextureCodec(), Bc3TextureCodec().decode(projected, CONFIG)
        key, png, _expected = edit(document)
        changed = image.encode(document, {key: png}, CONFIG)
        for replacements in ({}, {index.members[0].key: BytesIO(projected)}):
            built = BytesIO()
            codec.rebuild(BytesIO(raw), index, replacements, built, config)
            self.assertEqual(built.getvalue(), raw)
        built = BytesIO()
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(changed)}, built, config)
        self.assertEqual(raised.exception.code, 'stream_write_unsupported')
        self.assertEqual(built.getvalue(), b'')
        object.__setattr__(index, '_members_by_key', {})
        with self.assertRaises(GameAssetError):
            codec.read_member(BytesIO(raw), index, index.members[0].key, BytesIO(), config)

    def test_output_callback_native_source_mutation_fails_fresh_source_proof(self):
        raw, _, _ = native_bundle()
        source = BytesIO(raw)
        codec, config = Bc3UnityTextureBundleCodec(), {'variant': BUNDLE}
        index = codec.inspect(source, config)
        class Output(BytesIO):
            def write(self, value):
                written = super().write(value)
                source.seek(len(raw) - 1)
                source.write(b'X')
                return written
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, Output(), config)

    def test_actual_FileIO_bundle_ordinary_FS_host_fresh_delta(self):
        OWNED_COVERAGE['actual_Unity_FileIO_native_host_delta'] = False
        raw, _, _ = native_bundle(streamed=False)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        archive, image = Bc3UnityTextureBundleCodec(), Bc3TextureCodec()
        assets.register_archive_codec(archive)
        assets.register_image_codec(image)
        index = archive.inspect(BytesIO(raw), {'variant': BUNDLE})
        name = index.members[0].name
        def profile(payload):
            return GameProfile('owned:unity-bc3-host', '1.0.0', 'Owned BC3 Unity host', 'Unity', 'Synthetic',
                (GameSource('owned.bundle', CodecRef(archive.codec_id, '1.0.0', {'variant': BUNDLE}),
                    (GameAssetRule(name, 'image', CodecRef(image.codec_id, '1.0.0', CONFIG)),), sha256(payload).hexdigest()),))
        with tempfile.TemporaryDirectory(prefix='unity-bc3-owned-host-') as temporary:
            root = Path(temporary)
            original = root / 'owned.bundle'
            original.write_bytes(raw)
            with original.open('rb', buffering=0) as source:
                self.assertIs(type(source), FileIO)
                workspace = create_workspace({'owned.bundle': source}, profile(raw), root / 'workspace', assets, formats,
                    context=NativePackageContext('und', 'und'), reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 1)
            self.assertEqual(len(workspace.manifest['assets'][0]['frames']), 2)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.bundle').read_bytes(), raw)
            frame = workspace.manifest['assets'][0]['frames'][0]
            w, h, rgba = decode_png_rgba((workspace.root / frame['image_path']).read_bytes())
            pixel = b'\0\xff\0\xff' if rgba[:4] != b'\0\xff\0\xff' else b'\xff\0\0\xff'
            target = encode_rgba_png(w, h, pixel + rgba[4:])
            edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                image_replacements={frame['image_path']: target}, reserve_bytes=0)
            built = (edited.root / 'owned.bundle').read_bytes()
            with (edited.root / 'owned.bundle').open('rb', buffering=0) as source:
                fresh = create_workspace({'owned.bundle': source}, profile(built), root / 'fresh', assets, formats,
                    context=NativePackageContext('und', 'und'), reserve_bytes=0)
            fresh_frame = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((fresh.root / fresh_frame['image_path']).read_bytes()), decode_png_rgba(target))
            patch, rebuilt = BytesIO(), BytesIO()
            encode(BytesIO(raw), BytesIO(built), patch, original_size=len(raw), output_size=len(built))
            decode(BytesIO(raw), BytesIO(patch.getvalue()), rebuilt, original_size=len(raw), output_size=len(built))
            self.assertEqual(rebuilt.getvalue(), built)
            self.assertEqual(original.read_bytes(), raw)
            plain = PlainUnityFSArchiveCodec()
            outer_before, outer_after = plain.inspect(BytesIO(raw), {'variant': PLAIN}), plain.inspect(BytesIO(built), {'variant': PLAIN})
            for before, after in zip(outer_before.members[1:], outer_after.members[1:], strict=True):
                left, right = BytesIO(), BytesIO()
                plain.read_member(BytesIO(raw), outer_before, before.key, left, {'variant': PLAIN})
                plain.read_member(BytesIO(built), outer_after, after.key, right, {'variant': PLAIN})
                self.assertEqual(left.getvalue(), right.getvalue())
        OWNED_COVERAGE['actual_Unity_FileIO_native_host_delta'] = True


class UnityStrictSnapshotTests(unittest.TestCase):
    def test_late_cancellation_missing_caller_slot_refuses_all_returns(self):
        class Counter:
            def __init__(self):
                self.calls = 0
            def check(self):
                self.calls += 1
        for operation in ('empty', 'equal', 'changed'):
            codec = Bc3TextureCodec()
            raw, _body = texture(mips=2)
            doc = codec.decode(raw, CONFIG)
            counter = Counter()
            codec.cancellation = counter
            codec.decode(raw, CONFIG)
            canonical_calls = counter.calls
            class Mutate:
                def __init__(self):
                    self.calls, self.triggered = 0, False
                def check(self):
                    self.calls += 1
                    when = canonical_calls + 1 if operation == 'changed' else canonical_calls
                    if self.calls == when:
                        self.triggered = True
                        object.__delattr__(doc.state.layout, 'prefix')
            mutate = Mutate()
            codec.cancellation = mutate
            targets = {} if operation == 'empty' else {doc.frames[0].frame_id:
                doc.frames[0].png if operation == 'equal' else edit(doc)[1]}
            with self.subTest(operation=operation):
                with self.assertRaises(GameAssetError) as raised:
                    codec.encode(doc, targets, CONFIG)
                self.assertTrue(mutate.triggered)
                self.assertEqual(raised.exception.code, 'snapshot')
