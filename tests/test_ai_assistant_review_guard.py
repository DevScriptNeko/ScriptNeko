"""Review revocation rolls back real SQLite mutations before publication."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from scriptneko.adapters.persistence.sqlite import UnitOfWork
from scriptneko.services.ai_assistant_review import guarded_service
from scriptneko.services.edits import EditError


class AssistantReviewGuardTests(TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/'review.sqlite3'
        self.factory=partial(UnitOfWork,self.path)
        with self.factory(write=True) as work:
            work.connection.execute('CREATE TABLE mutations(value TEXT)')
            work.commit()
        self.enabled=True
        self.service=SimpleNamespace(work=self.factory)
        def authorize(work):
            if not self.enabled:
                raise EditError('disabled','AI chat was disabled during review')
        self.bound=guarded_service(self.service,authorize)

    def saved(self):
        with self.factory() as work:
            return [row['value'] for row in work.connection.execute('SELECT value FROM mutations')]

    def test_revocation_at_commit_rolls_back_all_canonical_writes(self):
        with self.assertRaises(EditError):
            with self.bound.work(write=True) as work:
                work.connection.execute("INSERT INTO mutations VALUES ('tag')")
                work.connection.execute("INSERT INTO mutations VALUES ('receipt')")
                self.enabled=False
                work.commit()
        self.assertEqual(self.saved(),[])
        # No writer lock or connection leaked from the failed guard.
        with self.factory(write=True) as work:
            work.connection.execute("INSERT INTO mutations VALUES ('independent')")
            work.commit()
        self.assertEqual(self.saved(),['independent'])

    def test_revoked_entry_never_reaches_the_mutation_and_releases_resources(self):
        self.enabled=False
        with self.assertRaises(EditError):
            with self.bound.work(write=True) as work:
                self.fail('Revoked work must never enter the mutation block')
        self.assertEqual(self.saved(),[])

    def test_current_guard_commits_without_mutating_the_shared_service_binding(self):
        self.assertIs(self.service.work,self.factory)
        with self.bound.work(write=True) as work:
            work.connection.execute("INSERT INTO mutations VALUES ('approved')")
            work.commit()
        self.assertEqual(self.saved(),['approved'])
        self.assertIs(self.service.work,self.factory)
