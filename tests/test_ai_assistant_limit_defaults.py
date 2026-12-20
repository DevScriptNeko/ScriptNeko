"""Larger new defaults never reset saved quotas, grants or paid usage."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from config import Config
from scriptneko.adapters.persistence.ai_assistant_limits import AiAssistantLimitsRepository
from scriptneko.adapters.persistence.ai_assistant_limits_schema import ai_assistant_limits
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.domain.ai_assistant_limits import (
    DEFAULT_ACCOUNT_LIMITS, DEFAULT_INSTALLATION_LIMITS, MAX_MEMBER_LIMITS,
    account_limits, effective, limits, request_reservation, validate_installation,
)
from scriptneko.services.edits import EditError


LOWER = dict(daily_tokens=50000, daily_calls=5, monthly_tokens=500000,
             max_output_tokens=1024, account_daily_tokens=10000,
             account_daily_calls=2, account_monthly_tokens=100000)


class AssistantLimitDefaultTests(unittest.TestCase):
    def test_new_defaults_and_existing_member_maximum_share_the_same_bounds(self):
        self.assertEqual(DEFAULT_INSTALLATION_LIMITS, dict(daily_tokens=10000000, daily_calls=2000,
            monthly_tokens=100000000, max_output_tokens=2048, account_daily_tokens=1000000,
            account_daily_calls=200, account_monthly_tokens=10000000))
        self.assertEqual(DEFAULT_ACCOUNT_LIMITS, dict(daily_tokens=1000000, daily_calls=200, monthly_tokens=10000000))
        self.assertEqual(DEFAULT_ACCOUNT_LIMITS, MAX_MEMBER_LIMITS)
        self.assertEqual(account_limits(validate_installation(DEFAULT_INSTALLATION_LIMITS)), DEFAULT_ACCOUNT_LIMITS)
        self.assertEqual(limits(DEFAULT_ACCOUNT_LIMITS), DEFAULT_ACCOUNT_LIMITS)
        self.assertEqual(request_reservation('system', 'user', DEFAULT_INSTALLATION_LIMITS['max_output_tokens']),
                         len(b'systemuser') + 4096 + 2048)

    def test_missing_configuration_gets_new_defaults_and_returns_independent_values(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'config.json'
            config = Config(path)
            self.assertEqual(config.get('AI_CHAT_LIMITS'), DEFAULT_INSTALLATION_LIMITS)
            copy = config.get('AI_CHAT_LIMITS')
            copy['daily_tokens'] = 1
            self.assertEqual(Config(path).get('AI_CHAT_LIMITS'), DEFAULT_INSTALLATION_LIMITS)
            self.assertEqual(DEFAULT_INSTALLATION_LIMITS['daily_tokens'], 10000000)

    def test_existing_complete_lower_or_former_default_configuration_is_preserved(self):
        former = dict(daily_tokens=1000000, daily_calls=200, monthly_tokens=10000000,
                      max_output_tokens=2048, account_daily_tokens=100000,
                      account_daily_calls=20, account_monthly_tokens=1000000)
        for values in (LOWER, former):
            with self.subTest(values=values), TemporaryDirectory() as temporary:
                path = Path(temporary) / 'config.json'
                current = Config(path)
                self.assertTrue(current.update({'AI_CHAT_LIMITS': deepcopy(values)}))
                saved = path.read_bytes()
                self.assertEqual(Config(path).get('AI_CHAT_LIMITS'), values)
                self.assertEqual(path.read_bytes(), saved)
                self.assertEqual(json.loads(saved)['AI_CHAT_LIMITS'], values)
                self.assertEqual(validate_installation(values), values)


class AssistantMemberDefaultTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.addCleanup(self.conn.close)
        # Real V54 seed on minimal V53 inputs deliberately retains old SQL
        # defaults. New grants must work on already-migrated installations too.
        self.conn.executescript('''
            CREATE TABLE translator_project_access(project_id TEXT,user_id INTEGER,granted_by INTEGER);
            CREATE TABLE ai_assistant_turns(id TEXT PRIMARY KEY,actor_id INTEGER,project_id TEXT,state TEXT,error_code TEXT,lease_owner TEXT,lease_until REAL);
            CREATE TABLE ai_assistant_exchanges(id TEXT PRIMARY KEY,turn_id TEXT,usage_tokens INTEGER,created_at REAL,request TEXT);
            CREATE TABLE ai_assistant_operations(actor_id INTEGER,operation_id TEXT,fingerprint TEXT,result TEXT);
        ''')
        self.pid = 'a' * 32
        self.now = 1791806400.
        self.conn.execute('INSERT INTO translator_project_access VALUES (?,2,1)', (self.pid,))
        ai_assistant_limits(self.conn, None)
        self.projects = ProjectsRepository(self.conn)
        self.ledger = AiAssistantLimitsRepository(self.conn)

    def test_new_member_uses_new_defaults_even_when_sql_defaults_are_historical(self):
        historical = self.projects.ai_chat_member(self.pid, 2)
        self.assertEqual(historical['ai_chat_limits'], dict(daily_tokens=100000, daily_calls=20, monthly_tokens=1000000))
        self.projects.grant(self.pid, 3, 1)
        new = self.projects.ai_chat_member(self.pid, 3)
        self.assertEqual(new['ai_chat_limits'], DEFAULT_ACCOUNT_LIMITS)
        self.assertFalse(new['allow_ai_chat'])
        self.assertEqual(self.projects.ai_chat_member(self.pid, 2), historical)
        self.assertEqual(new['ai_chat_revision'], 0)

    def test_existing_custom_grant_replay_preserves_permission_quotas_and_revision(self):
        custom = dict(daily_tokens=1234, daily_calls=3, monthly_tokens=5678)
        self.projects.ai_chat_update(self.pid, 2, True, custom)
        before = tuple(self.conn.execute('SELECT * FROM translator_project_access WHERE user_id=2').fetchone())
        version = tuple(self.conn.execute('SELECT * FROM project_ai_chat_member_versions WHERE user_id=2').fetchone())
        self.projects.grant(self.pid, 2, 1)
        self.assertEqual(tuple(self.conn.execute('SELECT * FROM translator_project_access WHERE user_id=2').fetchone()), before)
        self.assertEqual(tuple(self.conn.execute('SELECT * FROM project_ai_chat_member_versions WHERE user_id=2').fetchone()), version)

    def test_new_grants_do_not_reset_known_or_unknown_usage(self):
        for amount, settle in ((900, True), (1200, False)):
            identity = uuid4().hex
            self.ledger.reserve(identity, 2, self.pid, amount, 2048, self.now,
                                DEFAULT_INSTALLATION_LIMITS, DEFAULT_ACCOUNT_LIMITS)
            if settle:
                self.ledger.settle(identity, 101)
            else:
                self.ledger.unknown(identity)
        before = [tuple(row) for row in self.conn.execute('SELECT * FROM ai_assistant_token_reservations ORDER BY exchange_id')]
        totals = self.ledger.totals(self.now)
        self.projects.grant(self.pid, 2, 1)
        self.projects.grant(self.pid, 3, 1)
        self.assertEqual([tuple(row) for row in self.conn.execute('SELECT * FROM ai_assistant_token_reservations ORDER BY exchange_id')], before)
        self.assertEqual(self.ledger.totals(self.now), totals)
        self.assertEqual((totals['daily_tokens'], totals['daily_calls'], totals['retained_tokens']), (1301, 2, 1200))

    def test_larger_default_admits_previously_blocked_request_but_lower_member_cap_still_blocks(self):
        self.projects.grant(self.pid, 3, 1)
        member = self.projects.ai_chat_member(self.pid, 3)['ai_chat_limits']
        identity = uuid4().hex
        saved = self.ledger.reserve(identity, 3, self.pid, 150000, 2048, self.now,
                                    DEFAULT_INSTALLATION_LIMITS, DEFAULT_ACCOUNT_LIMITS, member)
        self.assertEqual(saved['output_limit'], 2048)
        lower = dict(daily_tokens=50000, daily_calls=2, monthly_tokens=500000)
        self.assertEqual(effective(DEFAULT_ACCOUNT_LIMITS, lower), lower)
        with self.assertRaises(EditError) as caught:
            self.ledger.reserve(uuid4().hex, 2, self.pid, 150000, 2048, self.now,
                                DEFAULT_INSTALLATION_LIMITS, DEFAULT_ACCOUNT_LIMITS, lower, detailed_errors=True)
        self.assertEqual(caught.exception.code, 'budget_request')
        self.assertEqual(self.ledger.totals(self.now, uid=2)['daily_calls'], 0)


if __name__ == '__main__':
    unittest.main()
