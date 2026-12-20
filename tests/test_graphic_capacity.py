"""Transaction-scoped graphic accounting preserves authoritative storage caps."""
from functools import partial
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

import test_project_packages as fixture
from scriptneko.adapters.graphic_images import GraphicImages
from scriptneko.adapters.image_derivatives import ImageDerivatives
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.project_graphics import GraphicsWork, ProjectGraphicsRepository
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.project_graphics import ProjectGraphics
from scriptneko.services import graphic_limits


class GraphicCapacityTests(TestCase):
    def setUp(self):
        self.fixture = fixture.ProjectPackagesTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.project = uuid4().hex
        self.fixture.conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES(?,?,?,?)',
            (self.project, 'Capacity', 'capacity', json.dumps(self.fixture.metadata | {'folder':'Capacity','allow_graphics':True})))
        self.fixture.conn.commit()
        self.images = GraphicImages(ImageDerivatives(self.fixture.root / 'derived'))
        self.service = ProjectGraphics(partial(GraphicsWork,self.fixture.database), self.images)
        self.actor = Actor(1)
        self.red, self.blue = self.prepared('red'), self.prepared('blue')

    def prepared(self, color):
        output = BytesIO()
        Image.new('RGBA',(12,8),color).save(output,'PNG')
        return self.images.prepare(BytesIO(output.getvalue()),color + '.png')

    def add(self, work, prepared=None, operation=None):
        prepared = prepared or self.red
        values = {'operation_id':operation or uuid4().hex,'name':prepared['filename']}
        return self.service.import_asset_prepared_in_work(work,self.actor,self.project,values,prepared)

    def usage(self, work):
        files, size = graphic_limits.usage(work.connection,self.project)
        physical = work.connection.execute('SELECT COALESCE(sum(size),0) FROM project_graphic_blobs').fetchone()[0]
        return files, size, physical

    def test_v70_quota_indexes_preserve_existing_inventory_and_cover_both_queries(self):
        database = self.fixture.root / 'capacity-v69.sqlite'
        migrate(database, migrations=MIGRATIONS[:69])
        other = uuid4().hex
        with GraphicsWork(database, write=True) as work:
            work.connection.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'Fixture','test','admin')")
            for pid, name in ((self.project, 'Capacity'), (other, 'Other')):
                work.connection.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES(?,?,?,?)',
                    (pid, name, name.lower(), json.dumps(dict(folder=name, allow_graphics=True))))
            self.add(work)
            self.add(work)
            removed = self.add(work)['graphic']
            archived = self.service.archive_in_work(work, self.actor, self.project, removed['id'], {
                'operation_id': uuid4().hex, 'expected_revision': removed['revision'], 'archived': True})
            self.service.purge_in_work(work, self.actor, self.project, removed['id'], {
                'operation_id': uuid4().hex, 'expected_revision': archived['graphic']['revision'], 'confirm': True})
            self.service.import_asset_prepared_in_work(work, self.actor, other,
                dict(operation_id=uuid4().hex, name='blue.png'), self.blue)
            work.commit()

        def inventory(conn):
            return {table: [tuple(row) for row in conn.execute('SELECT * FROM ' + table + ' ORDER BY id')]
                    for table in ('project_graphics', 'project_graphic_versions', 'project_graphic_blobs')}

        expected = (2, 2 * self.red['size'], self.red['size'] + self.blue['size'])
        with GraphicsWork(database) as work:
            self.assertEqual(self.usage(work), expected)
            before = inventory(work.connection)
        self.assertEqual(migrate(database, migrations=MIGRATIONS[:70]), 1)
        self.assertEqual(migrate(database, migrations=MIGRATIONS[:70]), 0)
        with GraphicsWork(database) as work:
            conn = work.connection
            self.assertEqual(inventory(conn), before)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            statements = []
            conn.set_trace_callback(statements.append)
            self.assertEqual(self.usage(work), expected)
            conn.set_trace_callback(None)
            plans = [' '.join(row['detail'] for row in conn.execute('EXPLAIN QUERY PLAN ' + sql))
                     for sql in statements]
            self.assertIn('COVERING INDEX graphic_project_size', plans[0])
            self.assertIn('COVERING INDEX graphic_install_size', plans[1])

    def test_batch_scans_quota_once_and_counts_deduplicated_versions_logically(self):
        sql = []
        with self.service.work(write=True) as work:
            work.connection.set_trace_callback(sql.append)
            for number in range(64):
                self.add(work,self.red if number % 2 else self.blue)
            normalized = [' '.join(statement.split()).lower() for statement in sql]
            self.assertEqual(sum(statement.startswith('select count(*), coalesce(sum(size),0) from project_graphic_versions') for statement in normalized),1)
            self.assertEqual(sum(statement == 'select coalesce(sum(size),0) from project_graphic_blobs' for statement in normalized),1)
            work.connection.set_trace_callback(None)
            self.assertEqual(self.usage(work),(64,32*(self.red['size']+self.blue['size']),self.red['size']+self.blue['size']))
            work.commit()
            self.assertEqual(work.graphics.capacity.projects,{})
            self.assertIsNone(work.graphics.capacity.global_bytes)

    def test_replayed_operation_does_not_consume_storage(self):
        operation = uuid4().hex
        with self.service.work(write=True) as work:
            first = self.add(work,operation=operation)
            for _ in range(5):
                self.assertEqual(self.add(work,operation=operation),first)
            self.assertEqual(self.usage(work),(1,self.red['size'],self.red['size']))
            self.assertEqual(work.graphics.capacity.projects[self.project],(1,self.red['size']))
            work.commit()

    def test_project_file_and_logical_byte_limits_remain_strict_with_duplicate_bytes(self):
        for name, maximum in (('MAX_PROJECT_FILES',1),('MAX_PROJECT_BYTES',self.red['size']*2-1)):
            with self.subTest(limit=name):
                with patch.object(graphic_limits,name,maximum),self.service.work(write=True) as work:
                    self.add(work)
                    with self.assertRaises(EditError) as rejected:
                        self.add(work)
                    self.assertEqual(rejected.exception.code,'too_large')
                    self.assertEqual(self.usage(work),(1,self.red['size'],self.red['size']))
                    # No commit: the next limit starts with an empty database.

    def test_global_physical_limit_allows_deduplication_and_denies_new_blob(self):
        with patch('scriptneko.adapters.persistence.project_graphics.MAX_GLOBAL_BYTES',self.red['size']):
            with self.service.work(write=True) as work:
                self.add(work)
                self.add(work)
                with self.assertRaises(EditError) as rejected:
                    with work.savepoint('denied'):
                        self.add(work,self.blue)
                self.assertEqual(rejected.exception.code,'too_large')
                self.add(work)
                self.assertEqual(self.usage(work),(3,self.red['size']*3,self.red['size']))
                work.commit()

    def test_uncommitted_work_rolls_back_accounting_and_new_work_starts_fresh(self):
        with self.service.work(write=True) as work:
            self.add(work)
            before = work.graphics.capacity
        self.assertEqual(before.projects,{})
        self.assertIsNone(before.global_bytes)
        with patch.object(graphic_limits,'MAX_PROJECT_FILES',1),self.service.work(write=True) as work:
            self.assertEqual(self.usage(work),(0,0,0))
            self.add(work,self.blue)
            self.assertEqual(self.usage(work),(1,self.blue['size'],self.blue['size']))
            work.commit()

    def test_savepoint_rollback_invalidates_both_project_and_global_snapshots(self):
        with patch.object(graphic_limits,'MAX_PROJECT_FILES',1),self.service.work(write=True) as work:
            with self.assertRaises(ValueError):
                with work.savepoint('rollback'):
                    self.add(work)
                    raise ValueError('synthetic rollback')
            self.add(work,self.blue)
            self.assertEqual(self.usage(work),(1,self.blue['size'],self.blue['size']))
            work.commit()

    def test_savepoint_release_keeps_successful_versions_in_next_admission(self):
        with patch.object(graphic_limits,'MAX_PROJECT_FILES',2),self.service.work(write=True) as work:
            self.add(work)
            with work.savepoint('release'):
                self.add(work)
            with self.assertRaises(EditError):
                self.add(work)
            self.assertEqual(self.usage(work),(2,self.red['size']*2,self.red['size']))
            work.commit()

    def test_purge_invalidates_usage_before_a_new_import_in_the_same_work(self):
        with patch.object(graphic_limits,'MAX_PROJECT_FILES',1),self.service.work(write=True) as work:
            imported = self.add(work)
            graphic = imported['graphic']
            archived = self.service.archive_in_work(work,self.actor,self.project,graphic['id'],{
                'operation_id':uuid4().hex,'expected_revision':graphic['revision'],'archived':True})
            self.service.purge_in_work(work,self.actor,self.project,graphic['id'],{
                'operation_id':uuid4().hex,'expected_revision':archived['graphic']['revision'],'confirm':True})
            self.add(work,self.blue)
            self.assertEqual(self.usage(work),(1,self.blue['size'],self.blue['size']))
            work.commit()

    def test_plain_repository_without_write_work_never_reuses_a_snapshot(self):
        with self.service.work(write=True) as work:
            repository = ProjectGraphicsRepository(work.connection)
            repository.require_capacity(self.project,1,self.red['size'])
            self.add(work)
            with patch.object(graphic_limits,'MAX_PROJECT_FILES',1),self.assertRaises(EditError):
                repository.require_capacity(self.project,1,self.red['size'])
            self.assertEqual(repository.capacity.projects,{})

    def test_concurrent_writers_cannot_share_a_stale_quota_snapshot(self):
        def upload(_):
            try:
                self.service.import_asset(self.actor,self.project,
                    {'operation_id':uuid4().hex,'name':'red.png'},BytesIO(self.red['content']),'red.png')
                return 'saved'
            except EditError as error:
                return error.code
        with patch.object(graphic_limits,'MAX_PROJECT_FILES',1),ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(upload,range(2))),['saved','too_large'])
        with self.service.work() as work:
            self.assertEqual(self.usage(work),(1,self.red['size'],self.red['size']))
