# SPDX-License-Identifier: GPL-3.0-only
"""Independent synthetic CRX row/channel/snapshot/palette/FileIO regressions."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import random
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_circus_crx import image as M
from plugins.vn_circus_crx.plugin import setup
from plugins.vn_circus_crx import rowops as R
from scriptneko.sdk import (GameAssetError, NativePackageContext,
    SingleFileArchiveCodec, PluginContext, profile_from_dict, decode_png_rgba, encode_rgba_png)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import workspace as workspace_api
from scriptneko.game_patches import delta as delta_api
from tests.circus_image_fixtures import crx, pixels


class CircusHostCallbackTests(unittest.TestCase):
    def test_graphic_decode_checks_active_host_cancellation_property(self):
        checks = []
        cancellation = SimpleNamespace(check=lambda: checks.append(True))
        host = SimpleNamespace(invocation=SimpleNamespace(cancellation=cancellation))
        context = PluginContext('vn_circus_crx', host=host)
        setup(context)
        codec = context.image_codecs['vn_circus_crx:crxg']
        decoded = codec.decode(crx(depth=0), {'variant': 'crxg-comp2-flags1-direct-mode0-v1'})
        self.assertEqual(decode_png_rgba(decoded.frames[0].png)[2], pixels(depth=0))
        self.assertTrue(checks)


def stream_native(width, height, colours, stream, *, left=-3, top=7, flags=1, compression=2, mode=0):
    return struct.pack('<4shhHHHHhH', b'CRXG', left, top, width, height, compression, flags, colours, mode) + zlib.compress(stream)


def row_encoding(control, row, previous, channels):
    # Owned mathematical encoder, independent of provider writer (always ctl0).
    if control == 0:
        return bytes([control]) + bytes((value if index < channels else (value - row[index - channels]) % 256)
                                       for index, value in enumerate(row))
    if control == 1:
        return bytes([control]) + bytes((value - previous[index]) % 256 for index, value in enumerate(row))
    if control == 2:
        return bytes([control]) + row[:channels] + bytes((row[index] - previous[index - channels]) % 256 for index in range(channels, len(row)))
    if control == 3:
        return bytes([control]) + bytes((row[index] - previous[index + channels]) % 256 for index in range(len(row) - channels)) + row[-channels:]
    if control == 4:
        value = bytearray([4]); width = len(row) // channels
        for channel in range(channels):
            plane = row[channel::channels]; value.append(plane[0])
            for index in range(width - 1):
                value.append(plane[index + 1])
                if plane[index] == plane[index + 1]:
                    value.extend((0, plane[index + 1]))
        return bytes(value)
    raise AssertionError(control)


def rgba_of_native(row, colours):
    stride = 3 if colours == 0 else 4
    value = bytearray()
    for start in range(0, len(row), stride):
        if colours == 0:
            blue, green, red = row[start:start + 3]; value.extend((red, green, blue, 255))
        else:
            inverse_alpha, blue, green, red = row[start:start + 4]; value.extend((red, green, blue, 255 - inverse_alpha))
    return bytes(value)


def fixture(colours=1, width=4, controls=(0, 1, 2, 3, 4)):
    channels = 3 if colours == 0 else 4
    previous = None; encoded = bytearray(); expected = bytearray()
    for y, control in enumerate(controls):
        row = bytes((index * 13 + y * 41) % 256 for index in range(width * channels))
        encoded.extend(row_encoding(control, row, previous, channels)); expected.extend(rgba_of_native(row, colours)); previous = row
    return stream_native(width, len(controls), colours, bytes(encoded)), bytes(expected)


def changed_png(png, *, alpha=None):
    width, height, original = decode_png_rgba(png)
    value = bytearray(original); value[0] ^= 37
    if alpha is not None:
        value[3] = alpha
    return encode_rgba_png(width, height, bytes(value)), bytes(value)


class CodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = M.CrxImageCodec()
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No external HTTP')))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No external sockets')))

    def test_public_registration_manifest_and_provider_scope(self):
        from plugin_manifest import validate_manifest
        context = PluginContext('vn_circus_crx')
        setup(context)
        manifest = json.loads((Path(M.__file__).parent / 'plugin.json').read_bytes())
        validate_manifest(manifest)
        self.assertEqual(set(context.archive_codecs), set(manifest['archive_codecs']))
        self.assertEqual(set(context.image_codecs), set(manifest['image_codecs']))
        self.assertEqual(set(context.formats), set(manifest['formats']))
        self.assertIn('vn_circus_crx:loose', context.archive_codecs)
        self.assertFalse(context.game_profiles)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertFalse(context.image_codecs[self.codec.codec_id].parallel_decode)

    def test_all_five_owned_row_controls_and_independent_channel_oracle(self):
        for colours in (0, 1):
            raw, expected = fixture(colours)
            document = self.codec.decode(raw, M.CONFIG)
            self.assertEqual(decode_png_rgba(document.frames[0].png), (4, 5, expected))
            self.assertEqual(document.state.header, raw[:20])
            self.assertEqual(self.codec.encode(document, {}, M.CONFIG), raw)
            self.assertEqual(self.codec.encode(document, {'image': document.frames[0].png}, M.CONFIG), raw)

    def test_positive_edit_reparse_preserves_header_alpha_and_other_pixels(self):
        for colours in (0, 1):
            raw, expected = fixture(colours)
            document = self.codec.decode(raw, M.CONFIG)
            replacement, target = changed_png(document.frames[0].png)
            output = self.codec.encode(document, {'image': replacement}, M.CONFIG)
            self.assertNotEqual(output, raw)
            self.assertEqual(output[:20], raw[:20])
            revised = self.codec.decode(output, M.CONFIG)
            self.assertEqual(decode_png_rgba(revised.frames[0].png)[2], target)
            self.assertEqual(target[1:], expected[1:])
            self.assertEqual(self.codec.encode(revised, {}, M.CONFIG), output)

    def test_transparent_rgb_and_alpha_are_retained(self):
        row = bytes((255, 12, 34, 56, 0, 90, 80, 70))
        raw = stream_native(2, 1, 1, row_encoding(0, row, None, 4))
        document = self.codec.decode(raw, M.CONFIG)
        self.assertEqual(decode_png_rgba(document.frames[0].png)[2], bytes((56, 34, 12, 0, 70, 80, 90, 255)))
        target, pixels = changed_png(document.frames[0].png, alpha=0)
        output = self.codec.encode(document, {'image': target}, M.CONFIG)
        self.assertEqual(decode_png_rgba(self.codec.decode(output, M.CONFIG).frames[0].png)[2], pixels)

    def test_24bit_transparency_is_typed_nonrepresentable(self):
        raw, _ = fixture(0)
        document = self.codec.decode(raw, M.CONFIG)
        target, _ = changed_png(document.frames[0].png, alpha=17)
        with self.assertRaises(GameAssetError) as caught:
            self.codec.encode(document, {'image': target}, M.CONFIG)
        self.assertEqual(caught.exception.code, 'nonrepresentable')

    def test_rle_positive_zero_and_maximum_runs(self):
        for width in (1, 2, 256):
            channels = 3
            body = b'\x04' + b''.join(bytes([value]) if width == 1 else bytes([value, value, width - 1]) for value in (23, 46, 69))
            raw = stream_native(width, 1, 0, body)
            self.assertEqual(decode_png_rgba(self.codec.decode(raw, M.CONFIG).frames[0].png)[2], bytes((69, 46, 23, 255)) * width)
        row = bytes((11, 22, 33)) * 7
        raw = stream_native(7, 1, 0, row_encoding(4, row, None, 3))
        self.assertEqual(decode_png_rgba(self.codec.decode(raw, M.CONFIG).frames[0].png)[2], bytes((33, 22, 11, 255)) * 7)

    def test_prior_row_references_and_unknown_row_controls_refuse(self):
        for control in (1, 2, 3, 5, 255):
            raw = stream_native(2, 1, 0, bytes([control]) + b'X' * 6)
            with self.assertRaises(GameAssetError) as caught:
                self.codec.decode(raw, M.CONFIG)
            self.assertEqual(caught.exception.code, 'row')
        for control in (2, 3):
            raw = stream_native(1, 1, 0, bytes([control, 3, 2, 1]))
            self.assertEqual(decode_png_rgba(self.codec.decode(raw, M.CONFIG).frames[0].png)[2], bytes((1, 2, 3, 255)))

    def test_run_overrun_truncated_rows_and_extra_rows_refuse(self):
        for body in (b'\x04\x01\x01\xff', b'\x00' + b'X' * 5, b'\x00' + b'X' * 6 + b'X'):
            with self.assertRaises(GameAssetError):
                self.codec.decode(stream_native(2, 1, 0, body), M.CONFIG)

    def test_zlib_checksum_dictionary_truncation_trailing_and_variant_gates(self):
        raw, _ = fixture()
        corrupt = bytearray(raw); corrupt[-1] ^= 1
        dictionary = zlib.compressobj(zdict=b'owned dictionary')
        dictionary_stream = dictionary.compress(b'owned dictionary') + dictionary.flush()
        values = [bytes(corrupt), raw[:-1], raw + b'X', raw + zlib.compress(b'extra'), raw[:20] + dictionary_stream]
        for offset, value in ((12, 1), (12, 3), (14, 0), (14, 17), (16, 256), (18, 1), (8, 0)):
            changed = bytearray(raw); struct.pack_into('<H', changed, offset, value); values.append(bytes(changed))
        for value in values:
            with self.subTest(bytes=len(value)), self.assertRaises(GameAssetError):
                self.codec.decode(value, M.CONFIG)

    def test_config_raw_dimension_and_png_view_budgets(self):
        raw, _ = fixture()
        for config in ({}, None, {'variant': 'other'}, {'variant': M.VARIANT, 'key': 'none'}):
            with self.assertRaises(GameAssetError):
                self.codec.decode(raw, config)
        for value in (bytearray(raw), b'X', stream_native(65535, 65535, 0, b'')):
            with self.assertRaises(GameAssetError):
                self.codec.decode(value, M.CONFIG)
        with patch.object(M, 'MAX_FRAME_PNGS', 33), self.assertRaises(GameAssetError):
            self.codec.decode(raw, M.CONFIG)

    def test_cancellation_and_caller_snapshot_mutation_are_rejected(self):
        raw, _ = fixture()
        def cancel():
            raise InterruptedError('owned cancel')
        with self.assertRaises(InterruptedError):
            M.CrxImageCodec(cancel).decode(raw, M.CONFIG)
        document = self.codec.decode(raw, M.CONFIG)
        class Changing(Mapping):
            def __iter__(self):
                return iter(['variant'])
            def __len__(self):
                return 1
            def __getitem__(self, key):
                object.__setattr__(document, 'api_version', True)
                return M.VARIANT
        with self.assertRaises(GameAssetError) as caught:
            self.codec.encode(document, {}, Changing())
        self.assertEqual(caught.exception.code, 'snapshot')

    def test_target_mapping_callbacks_and_cancellation_cannot_replace_document_authority(self):
        raw, _ = fixture()
        document = self.codec.decode(raw, M.CONFIG)
        class Changing(Mapping):
            def __iter__(self):
                return iter(['image'])
            def __len__(self):
                raise OverflowError('owned unusable len')
            def __getitem__(self, key):
                object.__setattr__(document.state, 'width', 99)
                return document.frames[0].png
        with self.assertRaises(GameAssetError) as caught:
            self.codec.encode(document, Changing(), M.CONFIG)
        self.assertEqual(caught.exception.code, 'snapshot')
        document = self.codec.decode(raw, M.CONFIG)
        def change_during_rows():
            object.__setattr__(document, 'api_version', True)
        with self.assertRaises(GameAssetError) as caught:
            M.CrxImageCodec(change_during_rows).encode(document, {}, M.CONFIG)
        self.assertEqual(caught.exception.code, 'snapshot')

    def test_snapshot_raw_state_frames_and_replacement_mapping_are_bound(self):
        raw, _ = fixture()
        cases = [('api_version', True), ('codec_id', 'other:codec'), ('raw', raw + b'X'), ('frames', ()), ('state', None)]
        for name, value in cases:
            document = self.codec.decode(raw, M.CONFIG); object.__setattr__(document, name, value)
            with self.subTest(field=name), self.assertRaises(GameAssetError):
                self.codec.encode(document, {}, M.CONFIG)
        document = self.codec.decode(raw, M.CONFIG)
        for replacements in (None, {'absent': document.frames[0].png}, {'image': bytearray(document.frames[0].png)}, {'X' * 33: b'X'}):
            with self.assertRaises(GameAssetError):
                self.codec.encode(document, replacements, M.CONFIG)
        document = self.codec.decode(raw, M.CONFIG)
        target, _ = changed_png(document.frames[0].png); object.__setattr__(document.frames[0], 'png', target)
        with self.assertRaises(GameAssetError) as caught:
            self.codec.encode(document, {}, M.CONFIG)
        self.assertEqual(caught.exception.code, 'snapshot')

    def test_missing_snapshot_slots_and_required_public_fields_are_typed(self):
        raw, _ = fixture()
        for field in ('raw', 'header', 'width', 'height', 'colours', 'views'):
            document = self.codec.decode(raw, M.CONFIG)
            object.__delattr__(document.state, field)
            with self.subTest(state=field), self.assertRaises(GameAssetError) as caught:
                self.codec.encode(document, {}, M.CONFIG)
            self.assertEqual(caught.exception.code, 'snapshot')
        for field in ('frame_id', 'png', 'width', 'height'):
            document = self.codec.decode(raw, M.CONFIG)
            object.__delattr__(document.frames[0], field)
            with self.subTest(frame=field), self.assertRaises(GameAssetError) as caught:
                self.codec.encode(document, {}, M.CONFIG)
            self.assertEqual(caught.exception.code, 'snapshot')
        for field in ('codec_id', 'raw', 'frames'):
            document = self.codec.decode(raw, M.CONFIG)
            object.__delattr__(document, field)
            with self.subTest(document=field), self.assertRaises(GameAssetError) as caught:
                self.codec.encode(document, {}, M.CONFIG)
            self.assertEqual(caught.exception.code, 'snapshot')

    def test_stable_tall_atlas_views_and_unselected_pixel_preservation(self):
        width, height = 2, 8193
        native_row = bytes((255, 4, 5, 6)) * width
        encoded = row_encoding(0, native_row, None, 4) * height
        raw = stream_native(width, height, 1, encoded)
        document = self.codec.decode(raw, M.CONFIG)
        self.assertEqual(len(document.frames), 5)
        self.assertEqual([frame.frame_id for frame in document.frames], [f'tile-{y}-0' for y in range(5)])
        self.assertEqual(sum(frame.width * frame.height for frame in document.frames), width * height)
        self.assertEqual(self.codec.encode(document, {}, M.CONFIG), raw)
        target, expected = changed_png(document.frames[2].png)
        output = self.codec.encode(document, {document.frames[2].frame_id: target}, M.CONFIG)
        revised = self.codec.decode(output, M.CONFIG)
        for index, (old, new) in enumerate(zip(document.frames, revised.frames)):
            self.assertEqual(decode_png_rgba(new.png)[2], expected if index == 2 else decode_png_rgba(old.png)[2])
        self.assertEqual(output[:20], raw[:20])

    def test_ordinary_public_fileio_workspace_noop_edit_fresh_and_delta(self):
        raw, _ = fixture()
        registry = GameAssetRegistry()
        registry.register_archive_codec(SingleFileArchiveCodec('vn_circus_crx:loose'))
        registry.register_image_codec(self.codec)
        def profile(digest):
            return profile_from_dict({'profile_id': 'owned_crx:host', 'version': '1.0.0', 'name': 'Owned CRX host',
                'engine': 'Owned independent CRX fixture', 'edition': 'Synthetic assets only',
                'sources': [{'name': 'owned.CRX', 'sha256': digest, 'archive': {'codec_id': 'vn_circus_crx:loose',
                    'version': '1.0.0', 'config': {'member_name': 'owned.CRX'}}, 'rules': [{'pattern': 'owned.CRX',
                        'kind': 'image', 'codec': {'codec_id': self.codec.codec_id, 'version': self.codec.version, 'config': M.CONFIG}}]}]})
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-crx-host-') as temporary:
            root = Path(temporary); source = root / 'owned.CRX'; source.write_bytes(raw)
            with source.open('rb', buffering=0) as stream:
                workspace = workspace_api.create_workspace({'owned.CRX': stream}, profile(sha256(raw).hexdigest()), root / 'workspace',
                    registry, FormatRegistry(), context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 1)
            asset = workspace.manifest['assets'][0]; self.assertEqual(asset['native_sha256'], sha256(raw).hexdigest())
            frame = asset['frames'][0]
            target, expected = changed_png((workspace.root / frame['image_path']).read_bytes())
            noop = workspace_api.export_workspace(workspace.root, root / 'noop', registry, FormatRegistry(), reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.CRX').read_bytes(), raw)
            edited = workspace_api.export_workspace(workspace.root, root / 'edited', registry, FormatRegistry(),
                image_replacements={frame['image_path']: target}, reserve_bytes=0)
            changed = (edited.root / 'owned.CRX').read_bytes(); self.assertEqual(changed[:20], raw[:20])
            with (edited.root / 'owned.CRX').open('rb', buffering=0) as stream:
                fresh = workspace_api.create_workspace({'owned.CRX': stream}, profile(sha256(changed).hexdigest()), root / 'fresh',
                    registry, FormatRegistry(), context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            revised_frame = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((fresh.root / revised_frame['image_path']).read_bytes())[2], expected)
            patch_file, restored = BytesIO(), BytesIO()
            delta_api.encode(BytesIO(raw), BytesIO(changed), patch_file, original_size=len(raw), output_size=len(changed))
            delta_api.decode(BytesIO(raw), BytesIO(patch_file.getvalue()), restored, original_size=len(raw), output_size=len(changed))
            self.assertEqual(restored.getvalue(), changed)
            self.assertEqual(source.read_bytes(), raw)



OWNED = sys.modules[__name__]


def none():
    pass


def reference_prefix(data, channels):
    output = bytearray(data)
    for index in range(channels, len(data)):
        output[index] = (output[index] + output[index - channels]) & 255
    return bytes(output)


def native_from_stream(width, channels, stream):
    return stream_native(width, 1, 0 if channels == 3 else 1, stream)


def palette_fixture(compression=2, *, fourth_seed=71, magenta=False):
    colours = 256 if compression == 2 else 258
    values = [[index, index * 3 % 256, index * 7 % 256] for index in range(256)]
    values[2] = values[1][:]
    if magenta:
        values[3] = [255, 0, 255]
    palette = bytes(value for index, rgb in enumerate(values)
                    for value in (rgb if colours == 256 else [*rgb, (index + fourth_seed) % 256]))
    plane = bytes((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12))
    stream = zlib.compress(plane)
    prefix = struct.pack('<4shhHHHHhH', b'CRXG', -12, 31, 4, 3, compression,
        1 if compression == 2 else 17, colours, 0) + palette
    if compression == 3:
        prefix += struct.pack('<i8HI', 1, 0, 0, 4, 3, 1, 1, 2, 1, len(stream))
    displayed = [([255, 255, 255] if rgb == [255, 0, 255] else rgb) for rgb in values]
    expected = bytes(value for index in plane for value in (*displayed[index], 255))
    return prefix + stream, expected, plane, values


def direct3_fixture(colours=1):
    raw, expected = OWNED.fixture(colours)
    prefix = struct.pack('<4shhHHHHhH', b'CRXG', -3, 7, 4, 5, 3, 17, colours, 0)
    prefix += struct.pack('<i8HI', 1, 0, 0, 4, 5, 1, 2, 2, 3, len(raw) - 20)
    return prefix + raw[20:], expected


def existing_palette_target(png):
    width, height, rgba = decode_png_rgba(png); changed = bytearray(rgba)
    changed[:4] = changed[12:16]
    return encode_rgba_png(width, height, bytes(changed)), bytes(changed)


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.codec = M.CrxImageCodec()

    def test_indexed_no_row_controls_rgb_oracle_and_byte_exact_empty_equal(self):
        for comp, variant in ((2, M.INDEXED2), (3, M.INDEXED3)):
            with self.subTest(compression=comp):
                raw, expected, plane, _ = palette_fixture(comp)
                config = {'variant': variant}; doc = self.codec.decode(raw, config)
                self.assertEqual(decode_png_rgba(doc.frames[0].png), (4, 3, expected))
                self.assertEqual(self.codec.encode(doc, {}, config), raw)
                self.assertEqual(self.codec.encode(doc, {'image': doc.frames[0].png}, config), raw)
                self.assertEqual(b''.join(M.index_rows(doc.state, lambda: None)), plane)

    def test_indexed_positive_preserves_palette_duplicate_indices_and_opaque_prefix(self):
        for comp, variant in ((2, M.INDEXED2), (3, M.INDEXED3)):
            raw, _, plane, _ = palette_fixture(comp)
            config = {'variant': variant}; doc = self.codec.decode(raw, config)
            png, expected = existing_palette_target(doc.frames[0].png)
            output = self.codec.encode(doc, {'image': png}, config)
            fresh = self.codec.decode(output, config)
            self.assertEqual(decode_png_rgba(fresh.frames[0].png)[2], expected)
            indices = b''.join(M.index_rows(fresh.state, lambda: None))
            self.assertEqual(indices, bytes((4,)) + plane[1:])
            self.assertEqual(indices[1], 2)  # Duplicate palette index remains2.
            self.assertEqual(output[:fresh.state.size_slot] if comp == 3 else output[:788],
                             raw[:doc.state.size_slot] if comp == 3 else raw[:788])
            self.assertEqual(fresh.state.palette, doc.state.palette)
            self.assertEqual(self.codec.encode(fresh, {}, config), output)

    def test_palette_fourth_byte_is_opaque_and_magenta_display_rule_is_explicit(self):
        for comp, variant in ((2, M.INDEXED2), (3, M.INDEXED3)):
            raw, expected, _, _ = palette_fixture(comp, magenta=True)
            doc = self.codec.decode(raw, {'variant': variant})
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], expected)
            self.assertEqual(expected[8:12], b'\xff' * 4)
            self.assertEqual(self.codec.encode(doc, {}, {'variant': variant}), raw)

    def test_indexed_absent_colour_or_transparency_refuses_without_quantization(self):
        for comp, variant in ((2, M.INDEXED2), (3, M.INDEXED3)):
            raw, _, _, _ = palette_fixture(comp); config = {'variant': variant}
            doc = self.codec.decode(raw, config); _, _, rgba = decode_png_rgba(doc.frames[0].png)
            for colour in (b'\x01\x02\x03\xff', rgba[:3] + b'\0'):
                target = encode_rgba_png(4, 3, colour + rgba[4:])
                with self.assertRaises(GameAssetError) as caught:
                    self.codec.encode(doc, {'image': target}, config)
                self.assertEqual(caught.exception.code, 'nonrepresentable')
                self.assertEqual(doc.raw, raw)

    def test_direct3_all_controls_oracle_alpha_and_positive_opaque_prefix(self):
        for colours in (0, 1):
            raw, expected = direct3_fixture(colours); config = {'variant': M.DIRECT3}
            doc = self.codec.decode(raw, config)
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], expected)
            self.assertEqual(self.codec.encode(doc, {}, config), raw)
            self.assertEqual(self.codec.encode(doc, {'image': doc.frames[0].png}, config), raw)
            target, expected = OWNED.changed_png(doc.frames[0].png)
            output = self.codec.encode(doc, {'image': target}, config)
            self.assertEqual(output[:40], raw[:40])
            self.assertEqual(struct.unpack_from('<I', output, 40)[0], len(output) - 44)
            self.assertEqual(decode_png_rgba(self.codec.decode(output, config).frames[0].png)[2], expected)

    def test_direct3_count_or_length_variant_never_guessed(self):
        raw, _ = direct3_fixture()
        malformed = []
        for count in (0, 2, -1):
            changed = bytearray(raw); struct.pack_into('<i', changed, 20, count); malformed.append(bytes(changed))
        for length in (len(raw), 0, len(raw) - 45, len(raw) - 43):
            changed = bytearray(raw); struct.pack_into('<I', changed, 40, length); malformed.append(bytes(changed))
        for value in malformed:
            with self.assertRaises(GameAssetError) as caught:
                self.codec.decode(value, {'variant': M.DIRECT3})
            self.assertEqual(caught.exception.code, 'variant')

    def test_new_variants_still_refuse_checksum_dictionary_trailing_and_extra_indices(self):
        raw, _, _, _ = palette_fixture(3); prefix = raw[:1068]; compressed = raw[1068:]
        def with_stream(stream):
            output = bytearray(prefix + stream); struct.pack_into('<I', output, 1064, len(stream)); return bytes(output)
        broken = bytearray(compressed); broken[-1] ^= 1
        dictionary = zlib.compressobj(zdict=b'owned'); dictionary_stream = dictionary.compress(b'own') + dictionary.flush()
        for stream in (bytes(broken), compressed + b'x', compressed[:-1], dictionary_stream, zlib.compress(b'x' * 13)):
            with self.assertRaises(GameAssetError): self.codec.decode(with_stream(stream), {'variant': M.INDEXED3})

    def test_variant_selector_is_exact_and_does_not_autodetect_native_forms(self):
        samples = [(OWNED.fixture()[0], M.VARIANT), (palette_fixture(2)[0], M.INDEXED2),
                   (direct3_fixture()[0], M.DIRECT3), (palette_fixture(3)[0], M.INDEXED3)]
        for raw, actual in samples:
            for selected in M.VARIANTS:
                if selected != actual:
                    with self.assertRaises(GameAssetError): self.codec.decode(raw, {'variant': selected})

    def test_missing_new_snapshot_fields_and_mutated_opaque_prefix_are_typed(self):
        raw, _, _, _ = palette_fixture(3); config = {'variant': M.INDEXED3}
        for field in ('prefix', 'offset', 'variant', 'size_slot', 'palette'):
            doc = self.codec.decode(raw, config); object.__delattr__(doc.state, field)
            with self.assertRaises(GameAssetError) as caught: self.codec.encode(doc, {}, config)
            self.assertEqual(caught.exception.code, 'snapshot')
        doc = self.codec.decode(raw, config)
        object.__setattr__(doc.state, 'prefix', doc.state.prefix[:-1] + bytes([doc.state.prefix[-1] ^ 1]))
        with self.assertRaises(GameAssetError) as caught: self.codec.encode(doc, {}, config)
        self.assertEqual(caught.exception.code, 'snapshot')

    def test_configuration_callback_cannot_authorize_mutated_palette_snapshot(self):
        from collections.abc import Mapping
        raw, _, _, _ = palette_fixture(3); config = {'variant': M.INDEXED3}; doc = self.codec.decode(raw, config)
        class Mutating(Mapping):
            def __iter__(self): return iter(('variant',))
            def __len__(self): return 1
            def __getitem__(self, key):
                object.__setattr__(doc.state, 'palette', bytes(1024)); return M.INDEXED3
        with self.assertRaises(GameAssetError) as caught: self.codec.encode(doc, {}, Mutating())
        self.assertEqual(caught.exception.code, 'snapshot')

    def test_ordinary_fileio_host_for_every_new_explicit_variant(self):
        for variant in (M.INDEXED2, M.DIRECT3, M.INDEXED3):
            with self.subTest(variant=variant):
                config = {'variant': variant}
                raw, expected = (direct3_fixture() if variant == M.DIRECT3 else palette_fixture(2 if variant == M.INDEXED2 else 3)[:2])
                case = OWNED.CodecTests('test_ordinary_public_fileio_workspace_noop_edit_fresh_and_delta')
                case.codec = self.codec
                with patch.object(OWNED, 'fixture', return_value=(raw, expected)), patch.object(M, 'CONFIG', config):
                    if variant == M.DIRECT3:
                        case.test_ordinary_public_fileio_workspace_noop_edit_fresh_and_delta()
                    else:
                        with patch.object(OWNED, 'changed_png', side_effect=existing_palette_target):
                            case.test_ordinary_public_fileio_workspace_noop_edit_fresh_and_delta()



class RowMathTests(unittest.TestCase):
    def test_exhaustive65536_unsigned_byte_pairs_add_and_subtract(self):
        left = bytes(range(256)) * 256
        right = b''.join(bytes((value,)) * 256 for value in range(256))
        self.assertEqual(R._modulo(left, right, False, none, M.fail),
                         bytes((a + b) & 255 for a, b in zip(left, right)))
        self.assertEqual(R._modulo(left, right, True, none, M.fail),
                         bytes((a - b) & 255 for a, b in zip(left, right)))


    def test_png_sub_prefix_including_maximum_native_width_and_alpha_bytes(self):
        for channels in (3, 4):
            for width in (1, 2, 17, 21845, 65535):
                raw = (bytes(range(256)) * ((width * channels + 255) // 256))[:width * channels]
                with self.subTest(channels=channels, width=width):
                    self.assertEqual(bytes(R.sub_prefix(raw, channels, none, M.fail)), reference_prefix(raw, channels))


    def test_stored_deflate_multiblock_has_exact_adler_eof_and_payload(self):
        for size in (1, 65534, 65535, 65536, 262141):
            raw = (bytes(range(256)) * ((size + 255) // 256))[:size]
            encoded = R._stored_zlib(raw)
            decoder = zlib.decompressobj(15)
            self.assertEqual(decoder.decompress(encoded), raw)
            self.assertTrue(decoder.eof)
            self.assertEqual(decoder.unused_data, b'')


    def test_horizontal_writer_delta_matches_independent_math_at_max_width(self):
        for channels in (3, 4):
            row = (bytes(range(256)) * ((65535 * channels + 255) // 256))[:65535 * channels]
            expected = bytes(value if index < channels else (value - row[index - channels]) & 255
                             for index, value in enumerate(row))
            self.assertEqual(R.horizontal_delta(row, channels, none, M.fail), expected)


    def test_first_row_None_and_single_pixel_diagonal_contract(self):
        for channels in (3, 4):
            row = bytes(range(channels))
            for control in (2, 3):
                self.assertEqual(R.predicted(control, row, None, channels, none, M.fail), row)
                with self.assertRaises(GameAssetError):
                    R.predicted(control, row * 2, None, channels, none, M.fail)
            with self.assertRaises(GameAssetError):
                R.predicted(1, row, None, channels, none, M.fail)


    def test_diagonal_predictors_match_independent_vectors(self):
        generator = random.Random(91731)
        for channels in (3, 4):
            raw = bytes(generator.randrange(256) for _ in range(997 * channels))
            previous = bytes(generator.randrange(256) for _ in raw)
            expected = {
                1: bytes((a + b) & 255 for a, b in zip(raw, previous)),
                2: raw[:channels] + bytes((raw[i] + previous[i - channels]) & 255 for i in range(channels, len(raw))),
                3: bytes((raw[i] + previous[i + channels]) & 255 for i in range(len(raw) - channels)) + raw[-channels:]}
            for control, value in expected.items():
                self.assertEqual(R.predicted(control, raw, previous, channels, none, M.fail), value)


    def test_control4_chunk_and_channel_boundaries_match_independent_oracle(self):
        for width in (1, 2, 17, 4095, 4096, 4097, 8193):
            for channels in (3, 4):
                # Repetitions on either side of literal-window boundaries,
                # including canonical zero-run spellings from the owned encoder.
                row = bytes((index // 11 + index % channels * 37) & 255 for index in range(width * channels))
                stream = OWNED.row_encoding(4, row, None, channels)
                raw = native_from_stream(width, channels, stream)
                expected = OWNED.rgba_of_native(row, 0 if channels == 3 else 1)
                for chunk in (1, 2, 3, 31, 4095, 4096, 65536):
                    pieces = tuple(stream[index:index + chunk] for index in range(0, len(stream), chunk))
                    with patch.object(M, 'inflate', return_value=iter(pieces)):
                        actual = b''.join(M.rows(M.header(raw), none))
                    self.assertEqual(actual, expected)


    def test_control4_last_pixel_does_not_eat_trailing_sentinel(self):
        for width in (1, 2, 8193):
            row = bytes((index * 17) & 255 for index in range(width * 4))
            raw = native_from_stream(width, 4, OWNED.row_encoding(4, row, None, 4) + b'X')
            for module in (M,):
                with self.assertRaises(GameAssetError) as caught:
                    list(module.rows(module.header(raw), none))
                self.assertEqual(caught.exception.code, 'trailing')


    def test_every_control4_truncation_is_typed(self):
        row = b'\7\10\11\12' * 5
        stream = OWNED.row_encoding(4, row, None, 4)
        for end in range(len(stream)):
            raw = native_from_stream(5, 4, stream[:end])
            codes = []
            for module in (M,):
                with self.assertRaises(GameAssetError) as caught:
                    list(module.rows(module.header(raw), none))
                codes.append(caught.exception.code)
            self.assertEqual(len(codes), 1)
            self.assertIsInstance(codes[0], str)


    def test_cancellation_and_resource_errors_are_never_fallback(self):
        def stop(): raise InterruptedError('owned stop')
        with self.assertRaises(InterruptedError): R.sub_prefix(b'\1\2\3', 3, stop, M.fail)
        with patch.object(R.ImageChops, 'add_modulo', side_effect=MemoryError('owned')):
            with self.assertRaises(MemoryError): R.predicted(1, b'\1\2\3', b'\4\5\6', 3, none, M.fail)


    def test_shape_guards_and_immutable_carrier_mode_validation(self):
        for row, channels in ((b'', 3), (b'1234', 3), (b'1' * (65536 * 4), 4), (b'123', True)):
            with self.assertRaises(GameAssetError): R.sub_prefix(row, channels, none, M.fail)
        with self.assertRaises(GameAssetError): R.predicted(1, b'123456', b'123', 3, none, M.fail)
        with self.assertRaises(GameAssetError): R.predicted(9, b'123', None, 3, none, M.fail)



if __name__ == '__main__':
    unittest.main()
