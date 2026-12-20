"""Independent migration and ledger-invariant audit, with no provider traffic."""
import json
import sqlite3
from unittest import TestCase
from uuid import uuid4

from scriptneko.adapters.persistence.ai_assistant_limits import AiAssistantLimitsRepository
from scriptneko.adapters.persistence.ai_assistant_limits_schema import ai_assistant_limits
from scriptneko.domain.ai_assistant_limits import DEFAULT_ACCOUNT_LIMITS, DEFAULT_INSTALLATION_LIMITS
from scriptneko.services.edits import EditError


class AssistantBudgetAuditTests(TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(':memory:')
        self.conn.row_factory=sqlite3.Row
        self.addCleanup(self.conn.close)
        # Minimal frozen V53 inputs consumed by V54, deliberately no new ledger.
        self.conn.executescript('''
            CREATE TABLE translator_project_access(project_id TEXT,user_id INTEGER,granted_by INTEGER);
            CREATE TABLE ai_assistant_turns(id TEXT PRIMARY KEY,actor_id INTEGER,project_id TEXT,state TEXT,error_code TEXT,lease_owner TEXT,lease_until REAL);
            CREATE TABLE ai_assistant_exchanges(id TEXT PRIMARY KEY,turn_id TEXT,usage_tokens INTEGER,created_at REAL,request TEXT);
            CREATE TABLE ai_assistant_operations(actor_id INTEGER,operation_id TEXT,fingerprint TEXT,result TEXT);
            CREATE TABLE translator_users(id INTEGER PRIMARY KEY AUTOINCREMENT);
        ''')
        self.uid=7
        self.pid='a'*32
        self.now=1791806400.

    def migrate(self):
        ai_assistant_limits(self.conn,None)
        return AiAssistantLimitsRepository(self.conn)

    def old_exchange(self,tokens,*,request=True):
        tid,eid=uuid4().hex,uuid4().hex
        self.conn.execute("INSERT INTO ai_assistant_turns VALUES (?,?,?,'completed',NULL,NULL,NULL)",(tid,self.uid,self.pid))
        self.conn.execute('INSERT INTO ai_assistant_exchanges VALUES (?,?,?,?,?)',(eid,tid,tokens,self.now,'{}' if request else None))
        return eid

    def test_legacy_positive_usage_is_exact_without_invented_output_bound(self):
        eid=self.old_exchange(43)
        ledger=self.migrate()
        row=ledger.reservation(eid)
        self.assertEqual((row['charged_tokens'],row['reported_tokens'],row['output_limit'],row['state']),(43,43,None,'settled'))
        self.assertEqual(ledger.totals(self.now,uid=self.uid)['daily_tokens'],43)

    def test_unbounded_legacy_unknown_is_not_refunded_by_time_caps_or_private_erasure(self):
        self.old_exchange(None)
        ledger=self.migrate()
        self.conn.execute('DELETE FROM ai_assistant_exchanges')
        self.conn.execute('DELETE FROM ai_assistant_turns')
        unlimited=dict(DEFAULT_INSTALLATION_LIMITS,daily_tokens=1000000000,monthly_tokens=10000000000,daily_calls=1000000)
        for now in (self.now,self.now+35*86400):
            with self.subTest(now=now),self.assertRaises(EditError) as error:
                ledger.reserve(uuid4().hex,self.uid,self.pid,100,2048,now,unlimited,DEFAULT_ACCOUNT_LIMITS)
            self.assertEqual(error.exception.code,'budget_unreconciled')

    def test_erased_legacy_admission_remains_an_unknown_barrier(self):
        self.conn.execute('INSERT INTO ai_assistant_operations VALUES (?,?,?,?)',
            (self.uid,uuid4().hex,'b'*64,json.dumps(dict(kind='admission',turn_id=uuid4().hex))))
        ledger=self.migrate()
        self.assertEqual(ledger.unreconciled(),1)
        with self.assertRaises(EditError) as error:
            ledger.reserve(uuid4().hex,self.uid,self.pid,100,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
        self.assertEqual(error.exception.code,'budget_unreconciled')

    def test_new_unknown_charge_survives_hard_account_deletion_and_no_receipt_rewrite(self):
        ledger=self.migrate()
        eid=uuid4().hex
        self.conn.execute('INSERT INTO translator_users(id) VALUES (?)',(self.uid,))
        ledger.reserve(eid,self.uid,self.pid,999,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
        ledger.unknown(eid)
        self.conn.execute('DELETE FROM translator_users WHERE id=?',(self.uid,))
        self.assertEqual(ledger.totals(self.now)['daily_tokens'],999)
        with self.assertRaises(EditError):
            ledger.reserve(eid,self.uid,self.pid,1,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
        self.assertEqual(ledger.totals(self.now)['daily_calls'],1)

    def test_settlement_cannot_lower_a_previously_final_usage(self):
        ledger=self.migrate()
        eid=uuid4().hex
        ledger.reserve(eid,self.uid,self.pid,999,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
        ledger.settle(eid,43)
        ledger.settle(eid,43)
        with self.assertRaises(EditError):
            ledger.settle(eid,1)
        with self.assertRaises(EditError):
            ledger.settle(eid,0)
        self.assertEqual(ledger.reservation(eid)['charged_tokens'],43)
