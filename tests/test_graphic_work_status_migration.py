"""V61→V62 adopts work flags atomically without rewriting image/review evidence."""
from dataclasses import replace
from io import BytesIO
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_project_packages as package_fixture
import test_graphics_packages as graphics_fixture
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.module_access_schema import module_access


class GraphicWorkStatusMigrationTests(unittest.TestCase):
    seed_graphic = graphics_fixture.GraphicsPackageTests.seed_graphic

    def setUp(self):
        with patch.object(package_fixture, 'migrate', lambda path: migrate(path, migrations=MIGRATIONS[:61])):
            graphics_fixture.GraphicsPackageTests.setUp(self)
        # Keep the fixture's renamed empty context clock in the same FK graph.
        self.conn.execute('UPDATE project_context_versions SET project_id=? WHERE project_id=?',
                          (self.project, 'source-project'))
        self.conn.commit()

    def rows(self, *tables):
        return {name: [tuple(row) for row in self.conn.execute('SELECT * FROM ' + name + ' ORDER BY 1')]
                for name in tables}

    def legacy(self):
        schema = list(self.conn.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name'))
        # Current fixture projections read V63 withdrawals and V64 module
        # policies. Restore the exact V61 schema before exercising V62.
        self.conn.execute('CREATE TABLE project_graphic_version_deletions(version_id TEXT)')
        module_access(self.conn, None)
        self.conn.commit()
        try:
            stale, _ = self.seed_graphic()
            created = self.service.import_asset(self.actor, self.project,
                dict(operation_id=uuid4().hex, name='Rejected original'), BytesIO(package_fixture.tiny_png('blue')), 'rejected.png')
            rejected = created['graphic']
            localized = self.service.upload_version(self.actor, self.project, rejected['id'],
                dict(operation_id=uuid4().hex, expected_revision=rejected['revision'], kind='localized', locale='pl',
                     source_version_id=created['version']['id']), BytesIO(package_fixture.tiny_png('black')), 'rejected-pl.png')
            self.service.review(self.actor, self.project, rejected['id'], localized['version']['id'],
                dict(operation_id=uuid4().hex, expected_revision=0, expected_source_version_id=created['version']['id'], state='in_review'))
            prepared = self.service.images.prepare(BytesIO(package_fixture.tiny_png('green')), 'new-source.png')
            with self.service.work(write=True) as work:
                source = work.graphics.add_version(1, self.project, stale['id'], 'source', 'en', None, prepared)
                work.graphics.update(stale['id'], {'current_source_version_id': source})
                work.commit()
            self.conn.execute("UPDATE project_graphic_localizations SET status='changes_requested',approved_version_id=NULL WHERE graphic_id=?", (rejected['id'],))
        finally:
            for table in ('project_graphic_version_deletions', 'module_access_operations',
                          'project_module_access', 'account_module_access'):
                self.conn.execute('DROP TABLE ' + table)
            self.conn.commit()
            self.assertEqual(list(self.conn.execute(
                'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')), schema)
            self.assertEqual(self.conn.execute('SELECT max(version) FROM schema_migrations').fetchone()[0], 61)
        self.conn.execute("CREATE INDEX retained_status_revision ON project_graphic_localizations(revision)")
        self.conn.commit()
        return stale['id'], rejected['id']

    def test_rebuild_adopts_stale_and_rejected_work_preserving_bytes_history_links_and_constraints(self):
        identifiers = self.legacy()
        evidence = self.rows('project_graphic_versions', 'project_graphic_blobs', 'project_graphic_reviews',
            'project_graphic_activity', 'project_graphic_comments', 'task_graphic_links')
        before = {row['graphic_id']: dict(row) for row in self.conn.execute('SELECT * FROM project_graphic_localizations')}
        self.assertEqual(migrate(self.database, migrations=MIGRATIONS[:62]), 1)
        after = {row['graphic_id']: dict(row) for row in self.conn.execute('SELECT * FROM project_graphic_localizations')}
        self.assertEqual(set(after), set(identifiers))
        for identifier in identifiers:
            self.assertEqual(after[identifier]['status'], 'todo')
            self.assertEqual(after[identifier]['revision'], before[identifier]['revision'] + 1)
            for name in set(before[identifier]) - {'status', 'revision'}:
                self.assertEqual(after[identifier][name], before[identifier][name], name)
        self.assertEqual(self.rows(*evidence), evidence)
        self.assertEqual(list(self.conn.execute('PRAGMA foreign_key_check')), [])
        self.assertIsNotNone(self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='retained_status_revision'").fetchone())
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE project_graphic_localizations SET status='changes_requested'")
        self.conn.rollback()
        self.assertEqual(migrate(self.database, migrations=MIGRATIONS[:62]), 0)

    def test_failure_rolls_back_the_rebuild_statuses_and_migration_ledger(self):
        self.legacy()
        before = self.rows('project_graphic_localizations', 'project_graphic_versions', 'project_graphic_blobs',
                           'project_graphic_reviews', 'project_graphic_operations', 'schema_migrations')
        apply = MIGRATIONS[61].apply
        def interrupted(connection, source):
            apply(connection, source)
            raise RuntimeError('Synthetic interruption after the table rebuild')
        with self.assertRaises(RuntimeError):
            migrate(self.database, migrations=(*MIGRATIONS[:61], replace(MIGRATIONS[61], apply=interrupted)))
        self.assertEqual(self.rows(*before), before)
        sql = self.conn.execute("SELECT sql FROM sqlite_master WHERE name='project_graphic_localizations'").fetchone()[0]
        self.assertIn("'changes_requested'", sql)
        self.assertNotIn("'todo'", sql)
        self.assertEqual(list(self.conn.execute('PRAGMA foreign_key_check')), [])
