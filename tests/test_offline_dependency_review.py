"""Exact reviewed source/runtime bindings, using only disposable synthetic data."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from offline_dependency_review import (REVIEW_PATH, WINDOWS_REVIEW_PATH, bind_runtime, metadata,
                                       verify_source, verify_source_reader)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class DependencyReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.material = 'tools/vendor/fixture-runtime/complete-source.tar'
        self.write(self.material, b'synthetic corresponding source with build specification')
        self.runtime = {}
        self.record = dict(schema_version=1, status='scoped-requirements-verified',
                           review_id='synthetic-dependency-review', legal_guarantee=False,
                           open_gates=[], materials={self.material: sha((self.root / self.material).read_bytes())},
                           targets={}, resolved_gates=[dict(id='native-source-delivery', status='closed',
                                                           evidence=[self.material])])
        for target in ('windows-x86_64', 'linux-x86_64'):
            value = dict(target=target, files={'native.bin': sha(b'synthetic native code'),
                                             'licenses/COPYING': sha(b'synthetic original notice')},
                         notices=['licenses/COPYING'], packages=[dict(name='NumPy', version='2.5.4')])
            raw = json.dumps(value).encode()
            self.runtime[target] = value, raw
            self.record['targets'][target] = dict(runtime_manifest_sha256=sha(raw),
                                                 required_files=dict(value['files']),
                                                 package_versions={'numpy': '2.5.4'})
        self.publish_record()

    def write(self, name, raw):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def publish_record(self, raw=None):
        self.write(REVIEW_PATH, raw or json.dumps(self.record).encode())
        self.hashes = {self.material: sha((self.root / self.material).read_bytes()),
                       REVIEW_PATH: sha((self.root / REVIEW_PATH).read_bytes())}

    def verify(self):
        return verify_source(self.root, self.hashes)

    def test_exact_source_and_two_runtimes_produce_scoped_not_legal_result(self):
        review = self.verify()
        for target, (value, raw) in self.runtime.items():
            self.assertEqual(bind_runtime(target, value, raw, review)['package_versions'], {'numpy': '2.5.4'})
        result = metadata(review)
        self.assertEqual(result['record_sha256'], self.hashes[REVIEW_PATH])
        self.assertEqual(result['status'], 'scoped-requirements-verified')
        self.assertIs(result['legal_guarantee'], False)
        self.assertNotIn('public_redistribution_clearance', result)

    def test_bounded_archive_reader_preserves_identical_review_and_material_checks(self):
        original = self.verify()
        members = {name:(self.root/name).read_bytes()for name in self.hashes}
        reads = []
        def read(name, maximum):
            reads.append((name,maximum))
            return members[name]
        checked = verify_source_reader(self.hashes, read, lambda name:sha(members[name]))
        self.assertEqual(checked, original)
        self.assertEqual(reads,[(REVIEW_PATH,1024*1024)])
        members[self.material] = b'changed member with old review binding'
        with self.assertRaisesRegex(ValueError,'material changed'):
            verify_source_reader(self.hashes,read,lambda name:sha(members[name]))
        with self.assertRaisesRegex(ValueError,'byte limit'):
            verify_source_reader(self.hashes,lambda name,maximum:b'x'*(maximum+1),lambda name:self.hashes[name])

    def test_windows_record_requires_exact_scope_and_every_package(self):
        target = 'windows-x86_64'
        del self.record['targets']['linux-x86_64']
        self.publish_record()
        with self.assertRaisesRegex(ValueError, 'runtime targets'):
            self.verify()
        def verify_windows():
            raw = json.dumps(self.record).encode()
            self.write(WINDOWS_REVIEW_PATH, raw)
            hashes = {**self.hashes, WINDOWS_REVIEW_PATH:sha(raw)}
            return verify_source(self.root, hashes, review_path=WINDOWS_REVIEW_PATH)
        reviewed = verify_windows()
        self.assertEqual(metadata(reviewed)['record_path'], WINDOWS_REVIEW_PATH)
        with self.assertRaisesRegex(ValueError, 'unreviewed runtime'):
            bind_runtime('linux-x86_64', *self.runtime['linux-x86_64'], reviewed)
        manifest = deepcopy(self.runtime[target][0])
        manifest['packages'].append(dict(name='unlisted-package', version='1.0'))
        raw = json.dumps(manifest).encode()
        self.record['targets'][target]['runtime_manifest_sha256'] = sha(raw)
        with self.assertRaisesRegex(ValueError, 'package version'):
            bind_runtime(target, manifest, raw, verify_windows())

    def test_combined_record_rejects_an_extra_package_on_either_platform(self):
        for target, (initial, _) in self.runtime.items():
            with self.subTest(target=target):
                value = deepcopy(initial)
                value['packages'].append(dict(name='unlisted-package', version='1.0'))
                raw = json.dumps(value).encode()
                self.record['targets'][target]['runtime_manifest_sha256'] = sha(raw)
                self.publish_record()
                with self.assertRaisesRegex(ValueError, 'package version'):
                    bind_runtime(target, value, raw, self.verify())

    def test_review_and_source_must_both_be_delivered_not_just_named_on_disk(self):
        for missing in (REVIEW_PATH, self.material):
            with self.subTest(missing=missing):
                hashes = dict(self.hashes)
                del hashes[missing]
                with self.assertRaisesRegex(ValueError, 'allowlisted|delivered source'):
                    verify_source(self.root, hashes)

    def test_missing_or_tampered_corresponding_source_fails_even_with_old_ledger(self):
        path = self.root / self.material
        path.write_bytes(b'substituted similarly named source')
        with self.assertRaisesRegex(ValueError, 'material changed'):
            self.verify()
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing dependency review material'):
            self.verify()

    def test_record_bytes_cannot_change_behind_source_membership(self):
        path = self.root / REVIEW_PATH
        path.write_bytes(path.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'record changed'):
            self.verify()

    def test_open_or_invented_decisions_cannot_be_labeled_verified(self):
        cases = [lambda r: r.update(open_gates=['notices-unresolved']),
                 lambda r: r.update(legal_guarantee=True),
                 lambda r: r.update(schema_version=True),
                 lambda r: r['resolved_gates'][0].update(status='pending'),
                 lambda r: r['resolved_gates'][0].update(evidence=['unlisted-source']),
                 lambda r: r['resolved_gates'].append(deepcopy(r['resolved_gates'][0])),
                 lambda r: r.update(targets={'linux-x86_64': r['targets']['linux-x86_64']})]
        original = deepcopy(self.record)
        for change in cases:
            with self.subTest(change=change):
                self.record = deepcopy(original)
                change(self.record)
                self.publish_record()
                with self.assertRaises(ValueError):
                    self.verify()

    def test_duplicate_json_and_nonfinite_numbers_are_rejected(self):
        raw = json.dumps(self.record).encode()
        for invalid in (raw[:-1] + b',"legal_guarantee":false}', raw.replace(b'"schema_version": 1', b'"schema_version": NaN')):
            with self.subTest(raw=invalid[:30]):
                self.publish_record(invalid)
                with self.assertRaisesRegex(ValueError, 'Duplicate|Non-finite'):
                    self.verify()

    def test_material_paths_cannot_escape_or_collide_on_supported_platforms(self):
        for unsafe in ('../outside', '/absolute', 'C:/outside', 'folder\\outside', 'NUL.txt', 'folder/../outside'):
            with self.subTest(path=unsafe):
                self.record['materials'] = {unsafe: 'a' * 64}
                self.record['resolved_gates'][0]['evidence'] = [unsafe]
                self.publish_record()
                with self.assertRaisesRegex(ValueError, 'Unsafe'):
                    self.verify()
        self.record['materials'] = {'Source.txt': 'a' * 64, 'source.txt': 'b' * 64}
        self.record['resolved_gates'][0]['evidence'] = ['Source.txt']
        self.publish_record()
        with self.assertRaisesRegex(ValueError, 'collide'):
            self.verify()

    def test_symlink_material_does_not_borrow_external_source(self):
        original = (self.root / self.material).read_bytes()
        external = self.root / 'external-source'
        external.write_bytes(original)
        path = self.root / self.material
        path.unlink()
        try:
            path.symlink_to(external)
        except OSError:
            self.skipTest('Symlink creation unavailable for this OS account')
        with self.assertRaisesRegex(ValueError, 'must not be a link'):
            self.verify()

    def test_changed_runtime_needs_a_new_review_even_if_members_have_valid_hashes(self):
        value, raw = self.runtime['linux-x86_64']
        changed = deepcopy(value)
        changed['files']['additional-native.so'] = sha(b'new unreviewed runtime')
        with self.assertRaisesRegex(ValueError, 'not bound'):
            bind_runtime('linux-x86_64', changed, json.dumps(changed).encode(), self.verify())
        with self.assertRaisesRegex(ValueError, 'parsed metadata disagree'):
            bind_runtime('linux-x86_64', changed, raw, self.verify())

    def test_recurated_manifest_cannot_omit_required_notice_or_change_pinned_package(self):
        value, _raw = self.runtime['windows-x86_64']
        for mutation, message in [('notice', 'material changed or missing'), ('version', 'package version')]:
            with self.subTest(mutation=mutation):
                changed = deepcopy(value)
                if mutation == 'notice':
                    del changed['files']['licenses/COPYING']
                    changed['notices'] = ['native.bin']
                else:
                    changed['packages'][0]['version'] = '2.6.0'
                raw = json.dumps(changed).encode()
                self.record['targets']['windows-x86_64']['runtime_manifest_sha256'] = sha(raw)
                self.publish_record()
                with self.assertRaisesRegex(ValueError, message):
                    bind_runtime('windows-x86_64', changed, raw, self.verify())

    def test_runtime_cannot_alias_duplicate_normalized_package_names(self):
        changed = deepcopy(self.runtime['windows-x86_64'][0])
        changed['packages'].append(dict(name='numpy', version='2.5.4'))
        raw = json.dumps(changed).encode()
        self.record['targets']['windows-x86_64']['runtime_manifest_sha256'] = sha(raw)
        self.publish_record()
        with self.assertRaisesRegex(ValueError, 'Duplicate normalized'):
            bind_runtime('windows-x86_64', changed, raw, self.verify())


if __name__ == '__main__':
    unittest.main()
