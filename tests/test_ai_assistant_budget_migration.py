"""Historic chat costs are preserved; unknown unbounded costs are never guessed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from scriptneko.adapters.persistence.ai_assistant_limits import AiAssistantLimitsRepository
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect, UnitOfWork
from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS, DEFAULT_ACCOUNT_LIMITS
from scriptneko.services.edits import EditError


class AssistantBudgetMigrationTests(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/'fixture.sqlite'
        migrate(self.path,migrations=MIGRATIONS[:53])
        self.pid='a'*32
        self.now=1791806400.
        with connect(self.path) as conn:
            conn.executemany('INSERT INTO translator_users(id,username,password_hash,role) VALUES (?,?,?,?)',
                [(uid,f'user{uid}','synthetic','admin') for uid in range(1,5)])
            conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,'Fixture','fixture','{\"templates\":[]}')",(self.pid,))
            conn.execute('INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,?,1)',(self.pid,))

    def old_turn(self,uid,state,*,tokens=None,request='{"system":"x","user":"y"}'):
        turn,exchange=uuid4().hex,uuid4().hex
        with connect(self.path) as conn:
            conn.execute('''INSERT INTO ai_assistant_turns
                (id,project_id,actor_id,operation_id,fingerprint,message,state,provider_plan,context,history,facts,
                 proposals,tag_suggestions,calls_used,created_at,updated_at)
                VALUES (?,?,?,?,'fingerprint','private',?,'{}','{}','[]','{}','[]','[]',1,?,?)''',
                (turn,self.pid,uid,uuid4().hex,state,self.now,self.now))
            conn.execute('''INSERT INTO ai_assistant_exchanges(id,turn_id,number,state,request,response,usage_tokens,created_at)
                VALUES (?,?,1,?,?,?, ?,?)''',(exchange,turn,'received' if state=='completed' else 'dispatching',request,
                    'private response' if state=='completed' else None,tokens,self.now))
        return turn,exchange

    def test_positive_usage_and_grants_survive_upgrade_without_replaying_pending_calls(self):
        queued,_=self.old_turn(1,'queued',request=None)
        running,_=self.old_turn(2,'running',tokens=17)
        complete,exchange=self.old_turn(3,'completed',tokens=25)
        self.assertEqual(migrate(self.path),len(MIGRATIONS)-53)
        with connect(self.path) as conn:
            repository=AiAssistantLimitsRepository(conn)
            self.assertEqual(repository.totals(self.now)['daily_tokens'],42)
            self.assertEqual(repository.totals(self.now)['daily_calls'],2)
            self.assertEqual(repository.reservation(exchange)['reported_tokens'],25)
            self.assertIsNone(repository.reservation(exchange)['output_limit'])
            self.assertEqual(repository.unreconciled(),0)
            self.assertEqual(conn.execute('SELECT state FROM ai_assistant_turns WHERE id=?',(queued,)).fetchone()[0],'failed')
            self.assertEqual(conn.execute('SELECT state FROM ai_assistant_turns WHERE id=?',(running,)).fetchone()[0],'uncertain')
            self.assertEqual(conn.execute('SELECT state FROM ai_assistant_turns WHERE id=?',(complete,)).fetchone()[0],'completed')
            self.assertEqual(conn.execute('SELECT allow_ai_chat FROM translator_project_access').fetchone()[0],0)
            before=list(conn.iterdump())
        self.assertEqual(migrate(self.path),0)
        with connect(self.path) as conn:
            self.assertEqual(list(conn.iterdump()),before)

    def test_unknown_historic_outcome_blocks_paid_chat_across_clock_and_limit_changes(self):
        turn,exchange=self.old_turn(1,'completed',tokens=0)
        migrate(self.path)
        with UnitOfWork(self.path,write=True) as work:
            repository=AiAssistantLimitsRepository(work.connection)
            self.assertEqual(repository.unreconciled(),1)
            self.assertIsNone(repository.reservation(exchange))
            for now in (self.now,self.now+366*86400):
                with self.assertRaises(EditError) as error:
                    repository.reserve(uuid4().hex,1,self.pid,100,2048,now,
                        dict(DEFAULT_INSTALLATION_LIMITS,daily_tokens=100000000,monthly_tokens=1000000000),DEFAULT_ACCOUNT_LIMITS)
                self.assertEqual(error.exception.code,'budget_unreconciled')
            work.connection.execute('DELETE FROM ai_assistant_turns WHERE id=?',(turn,))
            self.assertEqual(repository.unreconciled(),1)
            self.assertEqual(repository.totals(self.now)['daily_tokens'],0)
            work.commit()

    def test_pending_exchange_without_durable_request_was_not_dispatched(self):
        self.old_turn(1,'running',request=None)
        migrate(self.path)
        with connect(self.path) as conn:
            repository=AiAssistantLimitsRepository(conn)
            self.assertEqual(repository.unreconciled(),0)
            self.assertEqual(repository.totals(self.now)['daily_calls'],0)
