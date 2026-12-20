"""Typed V62 receipt adoption never edits forensic model or review evidence."""
from copy import deepcopy
import json
import sqlite3
import unittest

from scriptneko.adapters.persistence.graphic_status_receipts import migrate_graphic_status_receipts


class GraphicStatusReceiptTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.addCleanup(self.conn.close)
        for table in ('project_graphic_operations','graphic_ai_action_receipts'):
            self.conn.execute(f'''CREATE TABLE {table}(actor_id INTEGER,operation_id TEXT,
                project_id TEXT,fingerprint TEXT,result TEXT,created_at REAL,PRIMARY KEY(actor_id,operation_id))''')
        self.conn.execute('''CREATE TABLE project_graphic_reviews(project_id TEXT,graphic_id TEXT,
            version_id TEXT,state TEXT,revision INTEGER,created_at REAL)''')

    @staticmethod
    def response(*, status='changes_requested', stale=False, current='version'):
        localized = dict(locale='pl',revision=3,current_version_id=current,
                         approved_version_id=None,status=status,stale=stale)
        return dict(success=True,operation_id='operation',graphic=dict(id='graphic',project_id='project',
            status='stale' if stale else status,localization=deepcopy(localized)),localization=deepcopy(localized),
            request=dict(status='changes_requested',prompt='Exact changes_requested bytes'),
            snapshot=dict(localization=dict(status='changes_requested')))

    def save(self, value, table='project_graphic_operations', identity='operation', at=10.):
        self.conn.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)',
            (1,identity,'project','immutable-fingerprint',json.dumps(value),at))

    def read(self, table='project_graphic_operations', identity='operation'):
        return json.loads(self.conn.execute(f'SELECT result FROM {table} WHERE operation_id=?',(identity,)).fetchone()[0])

    def test_history_at_receipt_time_is_used_and_fingerprint_or_forensic_evidence_never_changes(self):
        value = self.response()
        self.save(value)
        self.conn.executemany('INSERT INTO project_graphic_reviews VALUES (?,?,?,?,?,?)',[
            ('project','graphic','version','in_review',1,5.),
            ('project','graphic','version','approved',2,9.),
            ('project','graphic','version','changes_requested',3,12.),
            ('foreign','graphic','version','changes_requested',99,8.)])
        migrate_graphic_status_receipts(self.conn)
        result = self.read()
        self.assertEqual(result['graphic']['status'],'todo')
        for localized in (result['localization'],result['graphic']['localization']):
            self.assertEqual(localized['status'],'todo')
            self.assertEqual((localized['current_review_state'],localized['current_review_revision']),('approved',2))
        self.assertEqual(result['request'],value['request'])
        self.assertEqual(result['snapshot'],value['snapshot'])
        self.assertEqual(tuple(self.conn.execute('SELECT fingerprint,created_at FROM project_graphic_operations').fetchone()),
                         ('immutable-fingerprint',10.))

    def test_embedded_version_review_is_exact_and_unchanged_while_stale_work_becomes_todo(self):
        value = self.response(status='approved',stale=True)
        value['version']=dict(id='version',review_state='changes_requested',review_revision=7)
        self.save(value,'graphic_ai_action_receipts')
        migrate_graphic_status_receipts(self.conn)
        result = self.read('graphic_ai_action_receipts')
        self.assertEqual(result['version'],value['version'])
        self.assertEqual(result['localization']['status'],'todo')
        self.assertEqual(result['graphic']['localization']['current_review_state'],'changes_requested')
        self.assertEqual(result['graphic']['localization']['current_review_revision'],7)
        self.assertTrue(result['graphic']['localization']['stale'])

    def test_missing_current_version_is_null_and_unreviewed_current_begins_at_draft_zero(self):
        self.save(self.response(status='not_started',current=None),identity='empty')
        self.save(self.response(status='in_progress'),identity='draft')
        migrate_graphic_status_receipts(self.conn)
        empty,draft = self.read(identity='empty')['localization'],self.read(identity='draft')['localization']
        self.assertEqual((empty['current_review_state'],empty['current_review_revision']),(None,None))
        self.assertEqual((draft['current_review_state'],draft['current_review_revision']),('draft',0))
        self.assertEqual(draft['status'],'in_progress')

    def test_only_typed_batch_response_slots_change_and_reapplying_is_byte_identical(self):
        response = self.response()
        batch = dict(success=True,operation_id='batch',results=[response,dict(success=True,job=dict(
            snapshot=dict(status='changes_requested'),request='Raw historical changes_requested'))])
        self.save(batch,'graphic_ai_action_receipts')
        migrate_graphic_status_receipts(self.conn)
        result=self.read('graphic_ai_action_receipts')
        self.assertEqual(result['results'][0]['graphic']['status'],'todo')
        self.assertEqual(result['results'][1],batch['results'][1])
        before=self.conn.execute('SELECT result FROM graphic_ai_action_receipts').fetchone()[0]
        migrate_graphic_status_receipts(self.conn)
        self.assertEqual(self.conn.execute('SELECT result FROM graphic_ai_action_receipts').fetchone()[0],before)


if __name__ == '__main__':
    unittest.main()
