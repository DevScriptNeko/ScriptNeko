"""V34 preserves original global queue destinations and ledger contents."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.queue_starts import QueueStartsRepository
from scriptneko.adapters.persistence.queue_controls import QueueControlsRepository


class QueueScopeMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.database=Path(self.temp.name)/'synthetic.db'
        migrate(self.database,migrations=MIGRATIONS[:33])
        with connect(self.database) as conn:
            conn.execute("INSERT INTO queue_start_operations(operation_id,actor_id,state) VALUES ('historical-global-operation',1,'pending'),('empty-global-operation',1,'completed')")
            conn.execute("INSERT INTO queue_start_items(operation_id,position,scope) VALUES ('historical-global-operation',0,?)", (json.dumps({'project_id':'a'*32,'document_id':None,'folder':'Old','file_key':'a.json'}),))
            conn.execute('INSERT INTO queue_pause_operations(operation_id,actor_id,revision,result) VALUES (?,?,?,?)',
                         ('historical-global-pause',1,'b'*64,json.dumps({'success':True,'affected':0})))
            self.old_items=[tuple(row) for row in conn.execute('SELECT * FROM queue_start_items')]

    def test_migration_preserves_global_receipts_and_never_infers_project_from_one_item(self):
        self.assertEqual(migrate(self.database,migrations=MIGRATIONS[:34]),1)
        with connect(self.database) as conn:
            starts=QueueStartsRepository(conn);pauses=QueueControlsRepository(conn)
            for operation in ('historical-global-operation','empty-global-operation'):
                self.assertIsNone(starts.operation(operation)['project_id'])
                self.assertIsNone(starts.start_result(operation)['project_id'])
            self.assertIsNone(pauses.queue_receipt('historical-global-pause')['project_id'])
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM queue_start_items')],self.old_items)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM queue_project_fences').fetchone()[0],0)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
        self.assertEqual(migrate(self.database,migrations=MIGRATIONS[:34]),0)

    def test_failure_rolls_back_added_scope_columns_and_keeps_old_ledger(self):
        original=MIGRATIONS[33]
        def fail(conn,path):
            original.apply(conn,path);raise RuntimeError('synthetic migration interruption')
        with self.assertRaises(RuntimeError):
            migrate(self.database,migrations=(*MIGRATIONS[:33],replace(original,apply=fail)))
        with connect(self.database) as conn:
            for table in ('queue_start_operations','queue_pause_operations'):
                self.assertNotIn('project_id',[row['name'] for row in conn.execute('PRAGMA table_info('+table+')')])
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],33)
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM queue_start_items')],self.old_items)
        self.assertEqual(migrate(self.database,migrations=MIGRATIONS[:34]),1)
