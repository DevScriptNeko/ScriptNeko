"""Ambiguous JSON cannot authorize adoption, cleanup or restore publication."""
import json
import unittest

import test_plugin_app as fixture
from scriptneko.adapters.project_import_recovery import ImportPublication
from scriptneko.adapters.integrity_json import read_evidence
from scriptneko.bootstrap.import_publications import publication
from scriptneko.bootstrap.recovery import restore_backup, verify_backup
from scriptneko.services.projects import ProjectError
import test_recovery as recovery_fixture


def duplicate_first_field(raw):
    data = json.loads(raw)
    key = next(iter(data))
    return ('{' + json.dumps(key) + ':' + json.dumps(data[key]) + ',' + raw[1:]).encode()


class JournalTests(fixture.AppTestCase):
    def test_duplicate_import_evidence_is_preserved_without_adopting_directory(self):
        runtime = fixture.application._get_current_object()
        content = runtime.paths.root / 'fixture-content'
        content.mkdir()
        (content / 'a.json').write_bytes(b'original content')
        receipt = {'upload_id':'a' * 32, 'sha256':'b' * 64, 'name':'New', 'actor_id':1}
        intent = ImportPublication(runtime.paths.projects, 'New', receipt)
        intent.prepare(content)
        target = runtime.paths.projects / 'New'
        content.rename(target)
        ambiguous = duplicate_first_field(intent.path.read_text(encoding='utf-8'))
        intent.path.write_bytes(ambiguous)
        with self.assertRaises(ProjectError):
            intent.prepare(target)
        relative = intent.path.relative_to(runtime.paths.root).as_posix()
        self.assertIsNone(publication(runtime.paths.root, relative))
        self.assertEqual(intent.path.read_bytes(), ambiguous)
        self.assertEqual((target / 'a.json').read_bytes(), b'original content')

    def test_duplicate_retirement_evidence_cannot_erase_committed_quarantine(self):
        runtime = fixture.application._get_current_object()
        project_id = fixture.project_id()
        (runtime.paths.projects / 'Fixture/keep.json').write_bytes(b'preserve ambiguous evidence')
        with runtime.project_work(write=True) as work:
            project = work.projects.get(project_id)
            runtime.project_retirements.stage(project)
            work.projects.retire(project)
            work.commit()
        _, journal, quarantine = runtime.project_retirements.paths(project_id)
        ambiguous = duplicate_first_field(journal.read_text(encoding='utf-8'))
        journal.write_bytes(ambiguous)
        with self.assertRaises(ProjectError):
            runtime.project_retirements.reconcile(project_id, strict=True)
        self.assertEqual(journal.read_bytes(), ambiguous)
        self.assertEqual((quarantine / 'keep.json').read_bytes(), b'preserve ambiguous evidence')


class ManifestTests(unittest.TestCase):
    setUp = recovery_fixture.RecoveryTests.setUp
    populated = recovery_fixture.RecoveryTests.populated
    backup = recovery_fixture.RecoveryTests.backup
    rewrite = recovery_fixture.RecoveryTests.rewrite

    def test_duplicate_manifest_is_rejected_before_restore_publishes_anything(self):
        self.populated()
        self.backup()
        malformed = self.rewrite(lambda entries: entries.__setitem__('RECOVERY.json',
            duplicate_first_field(entries['RECOVERY.json'].decode('utf-8'))))
        original = malformed.read_bytes()
        destination = self.root / 'rejected-restore'
        with self.assertRaises(ValueError):
            verify_backup(malformed)
        with self.assertRaises(ValueError):
            restore_backup(malformed, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(list(self.root.glob('.scriptneko-recovery-*')), [])
        self.assertEqual(malformed.read_bytes(), original)


class EvidenceParserTests(unittest.TestCase):
    def test_nested_ambiguity_and_non_json_constants_are_rejected_without_private_details(self):
        for raw in ['{"receipt":{"private":"secret","private":"secret"}}',
                    '{"private":NaN}', '{"private":Infinity}', '{"private":-Infinity}']:
            with self.subTest(raw=raw), self.assertRaises(ValueError) as error:
                read_evidence(raw)
            self.assertNotIn('private', str(error.exception))
            self.assertNotIn('secret', str(error.exception))
