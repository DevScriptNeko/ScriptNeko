"""Independent malformed-input and restore checks; tiny synthetic games only."""
from copy import deepcopy
import base64
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
import struct
import unittest
import zlib

import test_game_patches as fixtures
from scriptneko.game_patches.branding import normalize_branding
from scriptneko.game_patches.delta import decode, MAGIC, BLOCK, CHUNK
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.install import install_release, restore_originals
from scriptneko.game_patches.reader import load_release, validate_manifest, strict_json, MAX_JSON, MAX_JSON_DEPTH


class AdversarialDeltaTests(unittest.TestCase):
    def test_invalid_deflate_maps_to_public_payload_error(self):
        raw = b'\x1f\x8b\x08\0' + b'\0' * 6 + b'\xff' * 32
        output = BytesIO()
        with self.assertRaises(PatchError) as caught:
            decode(BytesIO(b'abc'), BytesIO(raw), output, original_size=3, output_size=3)
        self.assertEqual(caught.exception.code, 'invalid_payload')
        self.assertEqual(output.getvalue(), b'')

    def test_commands_cannot_read_outside_original_or_expand_past_declared_output(self):
        bad = [b'C' + struct.pack('<QI', 2**64 - 1, 1),
               b'C' + struct.pack('<QI', 0, BLOCK + 1),
               b'C' + struct.pack('<QI', 0, 0),
               b'A' + struct.pack('<I', CHUNK + BLOCK + 1),
               b'A' + struct.pack('<I', 4) + b'abcd']
        for command in bad:
            with self.subTest(command=command[:13]):
                raw = MAGIC + struct.pack('<QQ', 3, 3) + command + b'E'
                output = BytesIO()
                with self.assertRaises(PatchError):
                    decode(BytesIO(b'abc'), BytesIO(gzip.compress(raw)), output,
                           original_size=3, output_size=3)
                self.assertEqual(output.getvalue(), b'')

    def test_valid_stream_with_concatenated_nonempty_member_is_rejected(self):
        raw = MAGIC + struct.pack('<QQ', 3, 3) + b'A' + struct.pack('<I', 3) + b'xyzE'
        payload = gzip.compress(raw) + gzip.compress(b'additional bytes')
        with self.assertRaises(PatchError) as caught:
            decode(BytesIO(b'abc'), BytesIO(payload), BytesIO(), original_size=3, output_size=3)
        self.assertEqual(caught.exception.code, 'invalid_payload')


class AdversarialBrandingTests(unittest.TestCase):
    def test_tiny_png_header_claiming_400_megapixels_is_a_public_banner_error(self):
        def chunk(kind, raw):
            return struct.pack('>I', len(raw)) + kind + raw + struct.pack('>I', zlib.crc32(kind + raw) & 0xffffffff)
        raw = (b'\x89PNG\r\n\x1a\n'
               + chunk(b'IHDR', struct.pack('>IIBBBBB', 20000, 20000, 8, 6, 0, 0, 0))
               + chunk(b'IDAT', b'') + chunk(b'IEND', b''))
        with self.assertRaises(PatchError) as caught:
            normalize_branding({'title': 'Test', 'version': '1',
                                'banner': {'mime': 'image/png', 'data': base64.b64encode(raw).decode('ascii')}})
        self.assertEqual(caught.exception.code, 'invalid_banner')

    def test_plain_copy_rejects_nul_surrogate_and_unexpected_fields(self):
        for value in ({'title': 'bad\0title', 'version': '1'},
                      {'title': '\ud800', 'version': '1'},
                      {'title': 'Test', 'version': '1', 'script': 'run arbitrary code'},
                      {'title': 'Test', 'version': '1', 'accent': 'url(file:///private)'}):
            with self.subTest(value=repr(value)), self.assertRaises(PatchError):
                normalize_branding(value)


class AdversarialPackageTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PackageTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def assert_original_game(self, root):
        for name, raw in self.fixture.before.items():
            self.assertEqual((root / name).read_bytes(), raw)

    def test_traversal_ads_reserved_and_case_alias_paths_fail_after_valid_fingerprint(self):
        _, package, _ = self.fixture.package()
        source = load_release(package)
        paths = ['../outside', '/absolute', 'C:/drive', 'dir\\escape', 'scene.arc:stream',
                 '.scriptneko/state.json', 'aux.txt', 'dir/CON', 'dir/trailing.', 'dir/../escape',
                 '//server/share', 'dir/\ud800', 'dir//empty']
        for path in paths:
            with self.subTest(path=repr(path)):
                value = deepcopy(source)
                value['plan']['files'][0]['path'] = path
                value['files'][0]['path'] = path
                if not any(0xD800 <= ord(c) <= 0xDFFF for c in path):
                    fixtures.fingerprint(value['plan'])
                with self.assertRaises(PatchError):
                    validate_manifest(value)
        value = deepcopy(source)
        value['plan']['files'][1]['path'] = value['plan']['files'][0]['path'].upper()
        value['files'][1]['path'] = value['files'][0]['path'].upper()
        fixtures.fingerprint(value['plan'])
        with self.assertRaises(PatchError):
            validate_manifest(value)

    def test_manifest_duplicate_keys_nonfinite_and_deeply_nested_json_fail_closed(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}',
                    b'[' * 20000 + b'0' + b']' * 20000, b'\xff'):
            with self.subTest(prefix=raw[:20]), self.assertRaises(PatchError):
                strict_json(raw)
        _, package, _ = self.fixture.package()
        (package / 'patch.json').write_bytes(b' ' * (MAX_JSON + 1))
        with self.assertRaises(PatchError):
            load_release(package)

    def test_json_container_depth_has_a_platform_independent_boundary(self):
        for opening, closing in (('[', ']'), ('{"child":', '}')):
            for depth in (MAX_JSON_DEPTH, MAX_JSON_DEPTH + 1, 20000):
                raw = opening * depth + '0' + closing * depth
                with self.subTest(opening=opening, depth=depth):
                    if depth == MAX_JSON_DEPTH:
                        value = strict_json(raw)
                        for _ in range(depth):
                            value = value[0] if isinstance(value, list) else value['child']
                        self.assertEqual(value, 0)
                    else:
                        with self.assertRaises(PatchError) as caught:
                            strict_json(raw)
                        self.assertEqual(caught.exception.code, 'invalid_package')

    def test_json_depth_ignores_brackets_and_escaped_quotes_in_strings(self):
        value = {'text': ('[{"\\' * 20000) + '\\"quoted\\" end',
                 'nested': [{'text': ']}\\\\"[{'}]}
        self.assertEqual(strict_json(json.dumps(value)), value)

    def test_json_depth_preserves_supported_encodings_and_normal_manifest(self):
        value = {'text': 'Żółw 日本語 " [ ] { } \\', 'nested': [{'number': 1}]}
        raw = json.dumps(value, ensure_ascii=False)
        for encoding in ('utf-8', 'utf-8-sig', 'utf-16', 'utf-16-le', 'utf-16-be',
                         'utf-32', 'utf-32-le', 'utf-32-be'):
            for container in (bytes, bytearray):
                with self.subTest(encoding=encoding, container=container.__name__):
                    self.assertEqual(strict_json(container(raw.encode(encoding))), value)
                    too_deep = '[' * (MAX_JSON_DEPTH + 1) + '0' + ']' * (MAX_JSON_DEPTH + 1)
                    with self.assertRaises(PatchError) as caught:
                        strict_json(container(too_deep.encode(encoding)))
                    self.assertEqual(caught.exception.code, 'invalid_package')
        with self.assertRaises(PatchError):
            strict_json('\ufeff' + raw)
        _, package, _ = self.fixture.package()
        manifest = load_release(package)
        self.assertEqual(validate_manifest(strict_json(json.dumps(manifest))), manifest)

    def test_json_non_string_input_keeps_standard_decoder_type_errors(self):
        for value in (None, 1, [], {}, memoryview(b'{}')):
            with self.subTest(type=type(value).__name__), self.assertRaises(TypeError):
                strict_json(value)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_changed_payload_hash_fails_before_any_game_file_write(self):
        _, package, _ = self.fixture.package()
        manifest = load_release(package)
        payload = next(row['payload']['path'] for row in manifest['files'] if row['payload'])
        path = package / payload
        raw = bytearray(path.read_bytes())
        raw[len(raw) // 2] ^= 0x40
        path.write_bytes(raw)
        game = self.fixture.game()
        with self.assertRaises(PatchError) as caught:
            install_release(package, game)
        self.assertEqual(caught.exception.code, 'payload_changed')
        self.assert_original_game(game)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_self_consistent_malicious_output_digest_cannot_bypass_reconstruction_hash(self):
        _, package, _ = self.fixture.package()
        manifest = load_release(package)
        manifest['files'][0]['output']['sha256'] = 'f' * 64
        (package / 'patch.json').write_text(json.dumps(manifest), encoding='utf-8')
        game = self.fixture.game()
        with self.assertRaises(PatchError) as caught:
            install_release(package, game)
        self.assertEqual(caught.exception.code, 'output_mismatch')
        self.assert_original_game(game)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_missing_one_of_two_backups_aborts_restore_before_any_game_file_change(self):
        self.fixture.after['image.arc'] = b'Changed translated image archive'
        output = self.fixture.outputs[1]
        output['path'].write_bytes(self.fixture.after['image.arc'])
        output.update(fixtures.evidence(self.fixture.after['image.arc']))
        _, package, _ = self.fixture.package()
        game = self.fixture.game()
        install_release(package, game, backup=True)
        backups = list((game / '.scriptneko' / 'operations').glob('*/originals/*.bin'))
        self.assertEqual(len(backups), 2)
        backups[-1].write_bytes(b'corrupted original')
        with self.assertRaises(PatchError) as caught:
            restore_originals(package, game)
        self.assertEqual(caught.exception.code, 'baseline_unavailable')
        for name, raw in self.fixture.after.items():
            self.assertEqual((game / name).read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
