"""Patch delivery and offline installation use disposable synthetic games only."""
from copy import deepcopy
import base64
import gzip
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import random
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scriptneko.game_patches.branding import normalize_branding
from scriptneko.game_patches.delta import encode, decode, MAGIC, LEGACY_MAGIC, LEGACY_ALGORITHM, ALGORITHM, BLOCK, CHUNK
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.embedded import COOKIE, COOKIE_MAGIC
from scriptneko.game_patches.install import install_release, restore_originals, inspect_release, recover_release
from scriptneko.game_patches.package_build import create_package
from scriptneko.game_patches.reader import checked_stream, load_release, validate_manifest, strict_json


FIXTURE_LICENSE = b'Fixture runtime copyright and license notice.\nRedistribution permitted for tests.\n'


def synthetic_runtime():
    """Valid CArchive framing only; this test fixture is deliberately not runnable."""
    prefix, archive = b'MZ' + b'\0' * 126, b'fixture-toc'
    return prefix + archive + COOKIE.pack(COOKIE_MAGIC, len(archive) + COOKIE.size,
        0, len(archive), 314, b'python314.dll\0'.ljust(64, b'\0'))


def materialize_members(executable, directory):
    """Test-only loose fixture for legacy malformed-file and tamper cases.

    The delivered ZIP itself still has exactly EXE + README. Production readers
    use bounded embedded streams and never unpack these members into the game.
    """
    manifest = load_release(executable)
    members = {'patch.json': {}}
    banner = manifest['branding']['banner']
    if banner:
        members[banner['path']] = banner
    for item in manifest['files']:
        if item['payload']:
            members[item['payload']['path']] = item['payload']
    for name, expected in members.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with checked_stream(executable, name, expected) as source, path.open('xb') as target:
            while raw := source.read(CHUNK):
                target.write(raw)
    return manifest


def evidence(raw):
    return {'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def fingerprint(plan):
    value = {k: v for k, v in plan.items() if k != 'fingerprint'}
    plan['fingerprint'] = sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                              separators=(',', ':')).encode()).hexdigest()
    return plan


class DeltaTests(unittest.TestCase):
    def roundtrip(self, original, following):
        stream = BytesIO()
        result = encode(BytesIO(original), BytesIO(following), stream,
                        original_size=len(original), output_size=len(following))
        self.assertEqual(result, {'original_sha256': evidence(original)['sha256'],
                                  'output_sha256': evidence(following)['sha256']})
        output = BytesIO()
        self.assertEqual(decode(BytesIO(original), BytesIO(stream.getvalue()), output,
                                original_size=len(original), output_size=len(following)), evidence(following))
        self.assertEqual(output.getvalue(), following)
        return stream.getvalue()

    def test_empty_short_shifts_growth_and_shrink(self):
        rng = random.Random(121)
        original = rng.randbytes(BLOCK * 35 + 17)
        for following in (b'', b'hello', b'prefix\0' + original, original[13:],
                          original[:80000] + b'insert' + original[80000:], original, b'x' * 200000):
            with self.subTest(size=len(following)):
                payload = self.roundtrip(original, following)
                if len(following) > len(original):
                    self.assertLess(len(payload), 2 * BLOCK)

    def test_unrelated_replacement_and_repeated_anchors(self):
        self.roundtrip(b'\0' * (3 * BLOCK), b'\0' * (5 * BLOCK) + b'changed')
        self.roundtrip(random.Random(1).randbytes(80000), random.Random(2).randbytes(90000))

    def test_invalid_commands_truncation_bounds_and_trailing_data(self):
        header = MAGIC + struct.pack('<QQ', 3, 3)
        malformed = [b'', header, header + b'Z', header + b'E',
                     header + b'C' + struct.pack('<QI', 5, 3) + b'E',
                     header + b'A' + struct.pack('<I', 4) + b'abcdE',
                     header + b'A' + struct.pack('<I', 3) + b'abcEextra',
                     header + b'A' + struct.pack('<I', 0) + b'E']
        for raw in malformed:
            with self.subTest(raw=raw[-20:]), self.assertRaises(PatchError):
                decode(BytesIO(b'abc'), BytesIO(gzip.compress(raw)), BytesIO(), original_size=3, output_size=3)
        good = self.roundtrip(b'abc', b'def')
        with self.assertRaises(PatchError):
            decode(BytesIO(b'abc'), BytesIO(good[:-5]), BytesIO(), original_size=3, output_size=3)

    def test_cancel_and_declared_size_mismatch(self):
        def cancel():
            raise PatchError('aborted')
        with self.assertRaisesRegex(PatchError, 'aborted'):
            encode(BytesIO(b'abc'), BytesIO(b'def'), BytesIO(), original_size=3, output_size=3, checkpoint=cancel)
        with self.assertRaises(PatchError):
            encode(BytesIO(b'abc'), BytesIO(b'def'), BytesIO(), original_size=2, output_size=3)

    def test_tiny_copy_seek_amplification_is_rejected_before_writing(self):
        original = BytesIO(b'a' * BLOCK)
        raw = MAGIC + struct.pack('<QQ', BLOCK, BLOCK) + (b'C' + struct.pack('<QI', 0, 1)) * BLOCK + b'E'
        output = BytesIO()
        with self.assertRaises(PatchError):
            decode(original, BytesIO(gzip.compress(raw)), output, original_size=BLOCK, output_size=BLOCK)
        self.assertEqual(output.getvalue(), b'')

    def test_rekeyed_archive_with_changed_members_uses_small_generic_residual(self):
        original = random.Random(123).randbytes(5 * CHUNK)
        following = bytearray(original)
        # A changed index can re-key retained native members even though only
        # three dialogue records changed. The delivery must not need a parser.
        boundaries = (0, 83011, 355697, 1900041, len(original))
        key = random.Random(71).randbytes(20)
        for start, stop in zip(boundaries, boundaries[1:]):
            for position in range(start, stop):
                following[position] ^= key[(position - start) % len(key)]
        for position in (1677, 1500000, 2900000):
            following[position:position + 11] = b'three edits'
        payload = self.roundtrip(original, bytes(following))
        self.assertIn(b'X', gzip.decompress(payload)[24:40])
        self.assertLess(len(payload), 40000)

    def test_residual_probes_are_chunk_bounded_on_unrelated_data(self):
        from scriptneko.game_patches import delta
        original = random.Random(82).randbytes(4 * CHUNK)
        following = random.Random(83).randbytes(4 * CHUNK)
        with patch.object(delta, 'SCAN_BUDGET', BLOCK), patch.object(
                delta, '_worth_residual', wraps=delta._worth_residual) as probe:
            self.roundtrip(original, following)
        self.assertLessEqual(probe.call_count, len(following) // BLOCK + 1)

    def test_literal_flush_stays_bounded_when_scan_budget_ends_mid_buffer(self):
        from scriptneko.game_patches import delta

        # Crossing the budget during the reader's second chunk can leave a
        # pending literal and a full tail available at the same time.
        following = b'Z' * (3 * CHUNK)
        with patch.object(delta, 'SCAN_BUDGET', CHUNK - BLOCK // 2):
            self.roundtrip(b'', following)

    def test_repeated_failed_anchors_have_a_separate_io_and_seek_budget(self):
        from scriptneko.game_patches import delta

        class Meter(BytesIO):
            def __init__(self, raw):
                super().__init__(raw)
                self.read_bytes = self.seeks = 0

            def read(self, count=-1):
                raw = super().read(count)
                self.read_bytes += len(raw)
                return raw

            def seek(self, *args):
                self.seeks += 1
                return super().seek(*args)

        # Every target position shares all four original anchors, but never
        # the original random block contents. Count work rather than elapsed
        # time so even a memory-backed source cannot hide I/O amplification.
        original = b''.join(b'A' * 16 + random.Random(seed).randbytes(BLOCK - 16)
                            for seed in range(4))
        following = b'A' * (3 * CHUNK)
        stream, payload = Meter(original), BytesIO()
        budget = 4 * BLOCK
        with patch.object(delta, 'COMPARE_BUDGET', budget):
            encode(stream, BytesIO(following), payload,
                   original_size=len(original), output_size=len(following))
        chunks = len(following) // CHUNK + 2
        self.assertLessEqual(stream.read_bytes,
                             len(original) + budget + chunks * (CHUNK + 4 * BLOCK))
        self.assertLessEqual(stream.seeks, budget // BLOCK + chunks * 5)
        output = BytesIO()
        self.assertEqual(decode(BytesIO(original), BytesIO(payload.getvalue()), output,
                                original_size=len(original), output_size=len(following)), evidence(following))
        self.assertEqual(output.getvalue(), following)

    def test_cheap_reuse_continues_after_byte_scan_budget(self):
        from scriptneko.game_patches import delta
        original = random.Random(8).randbytes(4 * CHUNK)
        following = (random.Random(7).randbytes(CHUNK)
                     + bytes(value ^ 0x5a for value in original[CHUNK:]))
        with patch.object(delta, 'SCAN_BUDGET', BLOCK):
            payload = self.roundtrip(original, following)
        self.assertLess(len(payload), CHUNK + 30000)

    def test_original_v1_copy_and_literal_streams_remain_readable(self):
        original = random.Random(41).randbytes(BLOCK)
        wire = (LEGACY_MAGIC + struct.pack('<QQ', BLOCK, BLOCK + 3)
                + b'C' + struct.pack('<QI', 0, BLOCK)
                + b'A' + struct.pack('<I', 3) + b'endE')
        output = BytesIO()
        result = decode(BytesIO(original), BytesIO(gzip.compress(wire)), output,
                        original_size=BLOCK, output_size=BLOCK + 3)
        self.assertEqual(result, evidence(original + b'end'))
        self.assertEqual(output.getvalue(), original + b'end')

    def test_manifest_algorithm_must_match_wire_magic_before_any_output(self):
        for algorithm, magic in ((LEGACY_ALGORITHM, MAGIC), (ALGORITHM, LEGACY_MAGIC),
                                 ('unknown-delta', MAGIC)):
            with self.subTest(algorithm=algorithm, magic=magic):
                wire = magic + struct.pack('<QQ', 3, 3) + b'A' + struct.pack('<I', 3) + b'newE'
                output = BytesIO()
                with self.assertRaisesRegex(PatchError, 'invalid_payload'):
                    decode(BytesIO(b'old'), BytesIO(gzip.compress(wire)), output,
                           original_size=3, output_size=3, algorithm=algorithm)
                self.assertEqual(output.getvalue(), b'')
        for algorithm, magic in ((LEGACY_ALGORITHM, LEGACY_MAGIC), (ALGORITHM, MAGIC)):
            wire = magic + struct.pack('<QQ', 3, 3) + b'A' + struct.pack('<I', 3) + b'newE'
            output = BytesIO()
            self.assertEqual(decode(BytesIO(b'old'), BytesIO(gzip.compress(wire)), output,
                                    original_size=3, output_size=3, algorithm=algorithm), evidence(b'new'))
            self.assertEqual(output.getvalue(), b'new')

    def test_xor_bounds_truncation_and_old_version_opcode_are_rejected(self):
        for magic, offset, length, residual in (
                (MAGIC, 0, 0, b''), (MAGIC, 0, BLOCK - 1, b''),
                (MAGIC, 0, CHUNK + 1, b''), (MAGIC, 2 ** 64 - 1, BLOCK, b''),
                (MAGIC, BLOCK, BLOCK, b''), (MAGIC, 0, BLOCK, b'truncated'),
                (LEGACY_MAGIC, 0, BLOCK, b'\0' * BLOCK)):
            with self.subTest(magic=magic, offset=offset, length=length):
                wire = (magic + struct.pack('<QQ', BLOCK, BLOCK)
                        + b'X' + struct.pack('<QI', offset, length) + residual + b'E')
                output = BytesIO()
                with self.assertRaises(PatchError):
                    decode(BytesIO(b'x' * BLOCK), BytesIO(gzip.compress(wire)), output,
                           original_size=BLOCK, output_size=BLOCK)
                self.assertEqual(output.getvalue(), b'')

    def test_xor_cancellation_occurs_before_reading_or_writing_next_chunk(self):
        def cancel():
            raise PatchError('aborted')
        wire = MAGIC + struct.pack('<QQ', BLOCK, BLOCK) + b'X' + struct.pack('<QI', 0, BLOCK) + b'\0' * BLOCK + b'E'
        output = BytesIO()
        with self.assertRaisesRegex(PatchError, 'aborted'):
            decode(BytesIO(b'x' * BLOCK), BytesIO(gzip.compress(wire)), output,
                   original_size=BLOCK, output_size=BLOCK, checkpoint=cancel)
        self.assertEqual(output.getvalue(), b'')

    def test_cancellation_remains_active_while_gzip_drains_empty_tail_members(self):
        class ChunkedSource(BytesIO):
            def read(self, count=-1):
                return super().read(min(count, 8192) if count >= 0 else 8192)

        first = gzip.compress(MAGIC + struct.pack('<QQ', 0, 0) + b'E')
        source = ChunkedSource(first + gzip.compress(b'') * 4000)
        output = BytesIO()

        def cancel_in_tail():
            # The first command has already been read. Waiting until a later
            # raw read specifically exercises gzip's trailing-member drain,
            # rather than the normal checkpoint before decoding a command.
            if source.tell() > len(first) + 8192:
                raise PatchError('aborted')

        with self.assertRaisesRegex(PatchError, 'aborted'):
            decode(BytesIO(), source, output, original_size=0, output_size=0,
                   checkpoint=cancel_in_tail)
        self.assertLess(source.tell(), len(source.getvalue()))
        self.assertEqual(output.getvalue(), b'')


class PackageTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='sn-patch-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.before = {'data/日本語/scene.arc': b'Original dialogue archive\0' * 2000,
                       'image.arc': b'Untouched image archive'}
        self.after = dict(self.before, **{'data/日本語/scene.arc': b'Polish translated dialogue\0' * 2300})
        self.plan = fingerprint({'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
                                'files': [{'name': n, 'path': n, **evidence(raw)} for n, raw in self.before.items()]})
        self.originals, self.outputs = {}, []
        for index, (name, raw) in enumerate(self.before.items()):
            original, output = self.root / f'original{index}', self.root / f'output{index}'
            original.write_bytes(raw); output.write_bytes(self.after[name])
            self.originals[name] = original
            self.outputs.append({'name': name, 'path': output, **evidence(self.after[name])})
        self.runtime = self.root / 'trusted-runtime.exe'
        self.runtime.write_bytes(synthetic_runtime())
        self.resource = patch('scriptneko.game_patches.package_build.runtime_resource',
                              return_value=(self.runtime, evidence(self.runtime.read_bytes())))
        self.resource.start(); self.addCleanup(self.resource.stop)
        self.notice = patch('scriptneko.game_patches.package_build._runtime_notice', return_value=FIXTURE_LICENSE)
        self.notice.start(); self.addCleanup(self.notice.stop)
        self.branding = {'title': 'Island translation', 'version': '1.0', 'author': 'Team', 'accent': '#8b5cf6',
                         'welcome': '<script>literal text</script>', 'instructions': 'Select game folder',
                         'changelog': 'Translation', 'credits': 'Everyone', 'completion': 'Enjoy', 'banner': None}
        self.profile = {'profile_id': 'fixture:archive', 'version': '1.0.0', 'name': 'Fixture', 'engine': 'Fixture',
                        'private_key': 'MUST-NOT-BE-DISTRIBUTED', 'codec': {'codec_id': 'fixture:codec', 'version': '2.0'}}

    def package(self, banner=None):
        path = self.root / ('release-' + str(len(list(self.root.glob('release-*')))) + '.zip')
        branding = dict(self.branding, banner=banner)
        result = create_package(path, plan=self.plan, outputs=self.outputs, originals=self.originals,
                                profile=self.profile, locale='pl', branding=branding)
        extracted = self.root / ('extracted-' + path.stem)
        # This is a test's own generated fixture. Production never extracts an
        # attacker ZIP into the game folder; the recipient unpacks its delivery.
        with ZipFile(path) as archive:
            archive.extractall(extracted)
        materialize_members(extracted / 'ScriptNekoPatcher.exe', extracted)
        return path, extracted, result

    def game(self):
        root = self.root / 'game'
        root.mkdir()
        for name, raw in self.before.items():
            target = root / name; target.parent.mkdir(exist_ok=True, parents=True); target.write_bytes(raw)
        return root

    def test_zip_only_delta_runtime_branding_no_private_data(self):
        path, extracted, result = self.package()
        manifest = load_release(extracted)
        self.assertEqual(result['changed_files'], 1)
        self.assertEqual(result['sha256'], evidence(path.read_bytes())['sha256'])
        self.assertEqual(manifest['branding']['welcome'], self.branding['welcome'])
        self.assertNotIn('private_key', json.dumps(manifest))
        self.assertEqual(manifest['profile']['codecs'], [{'id': 'fixture:codec', 'version': '2.0'}])
        with ZipFile(path) as archive:
            self.assertEqual(set(archive.namelist()), {'ScriptNekoPatcher.exe', 'README.txt'})
            self.assertFalse(any(item.is_dir() for item in archive.infolist()))
            self.assertIn(FIXTURE_LICENSE, archive.read('README.txt'))
        with checked_stream(extracted / 'ScriptNekoPatcher.exe', 'patch.json', {}) as stream:
            self.assertNotIn(self.before['image.arc'], stream.read())

    def test_custom_readme_replaces_automatic_body_but_keeps_mandatory_license(self):
        self.branding['readme_text'] = 'Własne instrukcje 日本語\nOtwórz instalator.'
        path, _, _ = self.package()
        with ZipFile(path) as archive:
            raw = archive.read('README.txt')
        self.assertTrue(raw.startswith(self.branding['readme_text'].encode('utf-8')))
        self.assertNotIn(b'Island translation', raw)
        self.assertIn('LICENCJE I INFORMACJE O KOMPONENTACH'.encode('utf-8'), raw)
        self.assertTrue(raw.endswith(FIXTURE_LICENSE))

    def test_custom_readme_cannot_bypass_unavailable_runtime_license(self):
        self.branding['readme_text'] = 'Only my own instructions.'
        for notices in (b'', None):
            with self.subTest(notices=notices), patch(
                    'scriptneko.game_patches.package_build._runtime_notice', return_value=notices):
                with self.assertRaisesRegex(PatchError, 'runtime_unavailable'):
                    self.package()
        self.assertEqual(list(self.root.glob('release-*.zip')), [])

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_embedded_executable_direct_install_and_restore_without_loose_members(self):
        path, _, _ = self.package()
        delivered = self.root / 'recipient-delivery'
        with ZipFile(path) as archive:
            archive.extractall(delivered)
        self.assertEqual({item.name for item in delivered.iterdir()}, {'ScriptNekoPatcher.exe', 'README.txt'})
        executable = delivered / 'ScriptNekoPatcher.exe'
        self.assertEqual(load_release(executable)['branding']['title'], self.branding['title'])
        game = self.game()
        self.assertFalse(inspect_release(executable, game)['pending'])
        self.assertEqual(install_release(executable, game)['changed'], 1)
        for name, raw in self.after.items():
            self.assertEqual((game / name).read_bytes(), raw)
        self.assertEqual(restore_originals(executable, game)['changed'], 1)
        for name, raw in self.before.items():
            self.assertEqual((game / name).read_bytes(), raw)

    def test_old_manifest_accepts_v1_but_cannot_claim_new_delta_algorithm(self):
        _, extracted, _ = self.package()
        legacy = deepcopy(load_release(extracted))
        legacy['runtime_version'] = '1.0.0'
        legacy['branding'].pop('colors', None)
        payload = next(item['payload'] for item in legacy['files'] if item['payload'])
        payload['algorithm'] = LEGACY_ALGORITHM
        self.assertIs(validate_manifest(legacy), legacy)
        payload['algorithm'] = ALGORITHM
        with self.assertRaises(PatchError):
            validate_manifest(legacy)
        payload['algorithm'] = LEGACY_ALGORITHM
        legacy['runtime_version'] = '9.9.9'
        with self.assertRaises(PatchError):
            validate_manifest(legacy)

    def test_banner_is_decoded_sanitized_and_validated(self):
        from PIL import Image
        source = BytesIO(); Image.new('RGB', (300, 100), 'purple').save(source, 'JPEG', comment=b'private EXIF')
        banner = {'mime': 'image/jpeg', 'data': base64.b64encode(source.getvalue()).decode()}
        _, extracted, _ = self.package(banner)
        value = load_release(extracted)
        self.assertIsNotNone(value['branding']['banner'])
        with Image.open(extracted / 'assets/banner.png') as clean:
            self.assertEqual(clean.size, (1160, 290)); self.assertEqual(clean.info, {})
        with self.assertRaises(PatchError):
            normalize_branding(dict(self.branding, banner={'mime': 'image/png', 'data': banner['data']}))
        with self.assertRaises(PatchError):
            normalize_branding(dict(self.branding, banner={'mime': 'image/png', 'data': '!!!!'}))

    def test_manifest_rejects_traversal_collision_bad_hash_extra_keys_and_duplicates(self):
        _, extracted, _ = self.package(); manifest = load_release(extracted)
        variants = []
        for malicious in ('../outside', 'C:/game.arc', '.scriptneko/application.json', 'data/CON'):
            value = deepcopy(manifest); value['plan']['files'][0]['path'] = malicious; fingerprint(value['plan']); variants.append(value)
        value = deepcopy(manifest); value['files'][0]['payload']['path'] = '../payload.snd'; variants.append(value)
        value = deepcopy(manifest); value['files'][0]['output']['size'] = True; variants.append(value)
        value = deepcopy(manifest); value['branding']['command'] = 'run'; variants.append(value)
        value = deepcopy(manifest); value['plan']['fingerprint'] = 'f' * 64; variants.append(value)
        for value in variants:
            with self.assertRaises(PatchError): validate_manifest(value)
        with self.assertRaises(PatchError): strict_json('{"a":1,"a":2}')

    def test_generation_source_output_hash_and_no_change_fail_closed(self):
        self.originals[self.outputs[0]['name']].write_bytes(b'tampered')
        with self.assertRaises(PatchError): self.package()
        self.originals[self.outputs[0]['name']].write_bytes(self.before[self.outputs[0]['name']])
        self.outputs[0]['path'].write_bytes(b'tampered')
        with self.assertRaises(PatchError): self.package()
        self.outputs[0]['path'].write_bytes(self.before[self.outputs[0]['name']])
        self.outputs[0].update(evidence(self.before[self.outputs[0]['name']]))
        with self.assertRaisesRegex(PatchError, 'no_changes'): self.package()

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_install_repeat_update_from_retained_originals_and_restore(self):
        _, extracted, _ = self.package(); game = self.game()
        self.assertFalse(inspect_release(extracted, game)['pending'])
        result = install_release(extracted, game)
        self.assertEqual(result['changed'], 1)
        self.assertEqual((game / self.outputs[0]['name']).read_bytes(), self.after[self.outputs[0]['name']])
        self.assertEqual(install_release(extracted, game)['changed'], 0)
        self.after[self.outputs[0]['name']] = b'New version of the translation' * 2000
        self.outputs[0]['path'].write_bytes(self.after[self.outputs[0]['name']]); self.outputs[0].update(evidence(self.after[self.outputs[0]['name']]))
        self.branding['version'] = '1.1'
        _, second, _ = self.package()
        self.assertEqual(install_release(second, game)['changed'], 1)
        self.assertEqual((game / self.outputs[0]['name']).read_bytes(), self.after[self.outputs[0]['name']])
        self.assertEqual(restore_originals(second, game)['changed'], 1)
        self.assertEqual((game / self.outputs[0]['name']).read_bytes(), self.before[self.outputs[0]['name']])

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_backup_choice_on_repeat_is_separate_from_verified_restore(self):
        _, package, _ = self.package()
        for first in (False, True):
            for second in (False, True):
                with self.subTest(first=first, second=second):
                    game = self.game()
                    install = install_release(package, game, backup=first)
                    self.assertIs(install['backupRequested'], first)
                    self.assertIs(install['backupCreated'], first)
                    self.assertIs(install['restoreAvailable'], first)
                    again = install_release(package, game, backup=second)
                    self.assertEqual(again['changed'], 0)
                    self.assertIs(again['backupRequested'], second)
                    self.assertFalse(again['backupCreated'])
                    self.assertFalse(again['backup'])
                    self.assertIs(again['restoreAvailable'], first)
                    receipts = list((game / '.scriptneko/operations').glob('*/receipt.json'))
                    self.assertEqual(len(receipts), int(first))
                    if first:
                        restore_originals(package, game)
                    else:
                        with self.assertRaisesRegex(PatchError, 'baseline_unavailable'):
                            restore_originals(package, game)
                    for name, raw in (self.before if first else self.after).items():
                        self.assertEqual((game / name).read_bytes(), raw)
                    game.rename(self.root / f'game-{first}-{second}')

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_repair_to_exact_original_permits_install_then_restore(self):
        _, package, _ = self.package()
        game = self.game()
        install_release(package, game, backup=False)
        for name, raw in self.before.items():
            (game / name).write_bytes(raw)
        self.assertEqual(restore_originals(package, game)['changed'], 0)
        result = install_release(package, game, backup=True)
        self.assertTrue(result['restoreAvailable'])
        self.assertEqual(result['changed'], 1)
        for name, raw in self.after.items():
            self.assertEqual((game / name).read_bytes(), raw)
        restore_originals(package, game)
        for name, raw in self.before.items():
            self.assertEqual((game / name).read_bytes(), raw)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_corrupted_backup_is_not_reported_available_after_repeat(self):
        _, package, _ = self.package()
        game = self.game()
        install_release(package, game, backup=True)
        next((game / '.scriptneko/operations').glob('*/originals/0.bin')).write_bytes(b'bad backup')
        self.assertFalse(install_release(package, game, backup=True)['restoreAvailable'])
        with self.assertRaisesRegex(PatchError, 'baseline_unavailable'):
            restore_originals(package, game)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_payload_tamper_wrong_game_and_cancel_make_no_game_changes(self):
        _, extracted, _ = self.package(); game = self.game()
        payload = extracted / 'payload/0000.snd'; raw = payload.read_bytes(); payload.write_bytes(raw[:-1] + b'X')
        with self.assertRaises(PatchError): install_release(extracted, game)
        self.assertEqual((game / self.outputs[0]['name']).read_bytes(), self.before[self.outputs[0]['name']])
        payload.write_bytes(raw)
        def abort(): raise PatchError('aborted')
        with self.assertRaisesRegex(PatchError, 'aborted'): install_release(extracted, game, checkpoint=abort)
        (game / self.outputs[0]['name']).write_bytes(b'another game')
        with self.assertRaises(PatchError): install_release(extracted, game)
        self.assertEqual((game / self.outputs[0]['name']).read_bytes(), b'another game')
        self.assertFalse(inspect_release(extracted, game)['pending'])

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_manifest_payload_algorithm_mismatch_cannot_change_game(self):
        _, extracted, _ = self.package()
        manifest = load_release(extracted)
        payload = next(item['payload'] for item in manifest['files'] if item['payload'])
        # Keep a valid payload digest and a recognized algorithm, but bind the
        # current v2 wire stream to the v1 manifest contract incorrectly.
        payload['algorithm'] = LEGACY_ALGORITHM
        (extracted / 'patch.json').write_text(json.dumps(manifest), encoding='utf-8')
        game = self.game()
        with self.assertRaisesRegex(PatchError, 'invalid_payload'):
            install_release(extracted, game)
        for name, raw in self.before.items():
            self.assertEqual((game / name).read_bytes(), raw)
        self.assertFalse(inspect_release(extracted, game)['pending'])

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_cancel_during_apply_rolls_back_and_preserves_originals(self):
        _, extracted, _ = self.package(); game = self.game()
        phase = [None]
        def progress(value): phase[0] = value['phase']
        def cancel():
            if phase[0] == 'applying': raise PatchError('aborted')
        with self.assertRaises(PatchError): install_release(extracted, game, on_progress=progress, checkpoint=cancel)
        self.assertEqual((game / self.outputs[0]['name']).read_bytes(), self.before[self.outputs[0]['name']])
        self.assertFalse(inspect_release(extracted, game)['pending'])
        self.assertEqual(recover_release(extracted, game)['status'], 'none')


if __name__ == '__main__':
    unittest.main()
