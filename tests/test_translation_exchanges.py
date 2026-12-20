"""Exact attempt evidence on disposable installations; no provider/network calls."""

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from unittest.mock import patch

import test_plugin_app as fixture
from fixture_data import fixture_source
from scriptneko.adapters.persistence.job_queries import RESULT_BYTES
from scriptneko.adapters.persistence.migrations import migrate, MIGRATIONS
from scriptneko.sdk import TranslationResponse
from scriptneko.services.projects import ProjectError


class TranslationExchangeTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.path = self.runtime.paths.projects / 'Fixture/a.json'
        self.path.write_text(json.dumps({'entries': [
            {'id': '1', 'text': 'Hello'}, {'id': '2', 'text': 'Bye'}]}), encoding='utf-8')
        self.now = 1000.0
        self.runtime.jobs.clock = lambda: self.now
        self.job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {
            'BATCH_SIZE': 10, 'MAX_RETRIES': 5,
            'PLUGINS': {'deepseek': {'enabled': True, 'settings': {
                'model': 'frozen-model', 'temperature': 0.7, 'api_key': ['NEVER-EXPOSE-KEY']}}}},
            'fixture', 1)

    def attempts(self):
        return self.client.get('/api/v1/jobs/' + self.job['id']).json['attempts']

    def url(self, attempt=None):
        return '/api/v1/jobs/' + self.job['id'] + '/attempts/' + (attempt or self.attempts()[0]['id'])

    def exchange(self, attempt=None):
        response = self.client.get(self.url(attempt))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT / 'schemas/jobs.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/AttemptExchange',
                             'components': schema['components']}).validate(response.json)
        return response.json

    def run_response(self, text, tokens=0):
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse(text, tokens)) as provider:
            result = self.runtime.jobs.run_once(self.job['id'])
        provider.assert_called_once()
        return result, provider.call_args.args[1]

    def test_exact_request_response_and_tokens_are_private_frozen_evidence(self):
        raw = '1::  Witaj  \n2::Do widzenia\n'
        result, sent = self.run_response(raw, 37)
        self.assertEqual(result['state'], 'queued')
        exchange = self.exchange()
        self.assertEqual(exchange['request']['system'], sent.system)
        self.assertEqual(exchange['request']['user'], sent.user)
        self.assertEqual(exchange['request']['attempt'], sent.attempt)
        self.assertEqual(exchange['request']['model'], 'frozen-model')
        self.assertEqual(exchange['request']['settings']['temperature'], 0.7)
        self.assertEqual(exchange['response'], {'text': raw, 'tokens': 37})
        self.assertEqual(exchange['result'], {'1': 'Witaj', '2': 'Do widzenia'})
        self.assertNotIn('NEVER-EXPOSE-KEY', json.dumps(exchange))
        self.assertNotIn('api_key', exchange['request']['settings'])
        with self.runtime.edit_work() as work:
            before = '\n'.join(work.connection.iterdump())
        with patch.object(self.runtime.plugins, 'generate', side_effect=AssertionError('Read-only')):
            self.exchange()
        with self.runtime.edit_work() as work:
            self.assertEqual('\n'.join(work.connection.iterdump()), before)

    def test_malformed_response_is_retained_before_parse_without_retry(self):
        raw = 'I cannot produce the requested format.\n<literal> & text'
        result, _ = self.run_response(raw, 17)
        self.assertEqual(result['state'], 'failed')
        exchange = self.exchange()
        self.assertEqual(exchange['response'], {'text': raw, 'tokens': 17})
        self.assertIsNone(exchange['result'])
        with patch.object(self.runtime.plugins, 'generate', side_effect=AssertionError('No retry')):
            self.assertIsNone(self.runtime.jobs.run_once(self.job['id']))

    def test_failed_previous_attempt_never_gets_next_attempt_parsed_result(self):
        self.run_response('malformed response', 7)
        first = self.attempts()[0]['id']
        self.runtime.jobs.control(self.job['id'], 1, 'resume', confirm_retry=True)
        self.run_response('1::A\n2::B', 29)
        attempts = self.attempts()
        self.assertEqual(len(attempts), 2)
        self.assertIsNone(self.exchange(first)['result'])
        self.assertEqual(self.exchange(attempts[1]['id'])['result'], {'1': 'A', '2': 'B'})
        self.assertEqual(self.exchange(attempts[1]['id'])['request']['attempt'], 1)

    def test_response_storage_failure_is_uncertain_and_never_automatically_rebilled(self):
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('1::A\n2::B', 17)) as provider, \
                patch.object(self.runtime.jobs, 'capture_response', side_effect=OSError('SECRET failure')), \
                patch.object(self.runtime.api_logger, 'info') as logger:
            result = self.runtime.jobs.run_once(self.job['id'])
            self.now += 1000
            self.assertIsNone(self.runtime.jobs.run_once(self.job['id']))
        provider.assert_called_once()
        self.assertEqual(result['state'], 'uncertain')
        self.assertEqual(self.attempts()[0]['state'], 'uncertain')
        self.assertIsNone(self.exchange()['response'])
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn('SECRET', json.dumps([c.args[0] for c in logger.call_args_list]))

    def test_old_attempt_preserves_input_and_result_but_does_not_invent_raw_response(self):
        self.run_response('1::A\n2::B', 10)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translation_attempts SET response_text=NULL,response_tokens=NULL')
            work.commit()
        exchange = self.exchange()
        self.assertIsNotNone(exchange['request'])
        self.assertIsNone(exchange['response'])
        self.assertEqual(exchange['result'], {'1': 'A', '2': 'B'})

    def test_v36_upgrade_preserves_historical_results_without_reconstructing_responses(self):
        self.run_response('1::A\n2::B', 10)
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / 'v36.sqlite'
            # Build the real historical DDL; truncating a current ledger leaves
            # later columns in place and does not recreate a V36 installation.
            migrate(database, migrations=MIGRATIONS[:36])
            with self.runtime.edit_work() as work, closing(sqlite3.connect(database)) as older:
                older.execute('PRAGMA foreign_keys=ON')
                with older:
                    for table in ('translator_users', 'projects', 'documents', 'translation_jobs',
                                  'translation_batches', 'translation_attempts'):
                        columns = [row[1] for row in older.execute(f'PRAGMA table_info({table})')]
                        names = ','.join(columns)
                        rows = work.connection.execute(f'SELECT {names} FROM {table} ORDER BY rowid').fetchall()
                        older.executemany(f'INSERT INTO {table} ({names}) VALUES ({",".join("?" for _ in columns)})', rows)
                self.assertEqual(older.execute('SELECT version,name FROM schema_migrations ORDER BY version').fetchall(),
                                 [(item.version, item.name) for item in MIGRATIONS[:36]])
                self.assertFalse({'response_text', 'response_tokens'} & {
                    row[1] for row in older.execute('PRAGMA table_info(translation_attempts)')})
                baseline = older.execute('SELECT snapshot,result FROM translation_batches').fetchall()
                attempt_columns = [row[1] for row in older.execute('PRAGMA table_info(translation_attempts)')]
                attempt_query = 'SELECT ' + ','.join(attempt_columns) + ' FROM translation_attempts ORDER BY rowid'
                attempts = older.execute(attempt_query).fetchall()
                self.assertTrue(attempts)
                self.assertEqual(older.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:37]), 1)
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:37]), 0)
            with closing(sqlite3.connect(database)) as upgraded:
                self.assertEqual(upgraded.execute('SELECT snapshot,result FROM translation_batches').fetchall(), baseline)
                self.assertEqual(upgraded.execute(attempt_query).fetchall(), attempts)
                self.assertEqual(upgraded.execute('SELECT response_text,response_tokens FROM translation_attempts').fetchall(),
                                 [(None, None)])
                self.assertEqual(upgraded.execute('SELECT MAX(version),COUNT(*) FROM schema_migrations').fetchone(), (37, 37))
                self.assertEqual(upgraded.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(migrate(database), len(MIGRATIONS) - 37)
            self.assertEqual(migrate(database), 0)
            with closing(sqlite3.connect(database)) as upgraded:
                self.assertEqual(upgraded.execute('SELECT snapshot,result FROM translation_batches').fetchall(), baseline)
                self.assertEqual(upgraded.execute(attempt_query).fetchall(), attempts)
                self.assertEqual(upgraded.execute('SELECT response_text,response_tokens FROM translation_attempts').fetchall(),
                                 [(None, None)])
                self.assertEqual(upgraded.execute('SELECT version,name FROM schema_migrations ORDER BY version').fetchall(),
                                 [(item.version, item.name) for item in MIGRATIONS])
                self.assertEqual(upgraded.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_retention_wipes_all_three_payloads_without_removing_attempt_metadata(self):
        self.run_response('1::A\n2::B', 10)
        self.runtime.jobs.run_once(self.job['id'])
        self.runtime.job_retention.clock = lambda: 1000000
        scope = self.client.get('/api/v1/jobs/retention-scope?days=7').json
        command = {name: scope[name] for name in ('days', 'cutoff', 'revision')}
        command['operation_id'] = 'fixture-exchange-retention'
        self.assertEqual(self.client.post('/api/v1/jobs/retention', json=command).status_code, 200)
        exchange = self.exchange()
        self.assertEqual(exchange['compacted_at'], 1000000)
        for field in ('request', 'response', 'result'):
            self.assertIsNone(exchange[field])
        self.assertEqual(self.attempts()[0]['state'], 'received')
        with self.runtime.edit_work() as work:
            row = work.connection.execute('SELECT response_text,response_tokens FROM translation_attempts').fetchone()
            self.assertEqual(tuple(row), (None, None))

    def test_utf8_budget_is_checked_before_decoding_or_partial_disclosure(self):
        self.run_response('1::A\n2::B', 10)
        attempt_id = self.attempts()[0]['id']
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translation_attempts SET response_text=?', ('ą' * RESULT_BYTES,))
            work.commit()
        with self.runtime.job_queries.work() as work:
            with patch('scriptneko.adapters.persistence.job_queries.json.loads', side_effect=AssertionError('Too large')), \
                    self.assertRaises(ProjectError) as caught:
                work.jobs.exchange(self.job['id'], attempt_id)
            self.assertEqual(caught.exception.code, 'too_large')
        response = self.client.get(self.url(attempt_id))
        self.assertEqual((response.status_code, response.json['code']), (413, 'too_large'))
        self.assertNotIn('ą', response.get_data(as_text=True))

    def test_wrong_identity_retired_project_roles_and_queries_deny_private_contents(self):
        self.run_response('1::A\n2::B', 10)
        url = self.url()
        for suffix in ('?page=1', '?other=1', '?page=1&page=2'):
            self.assertEqual(self.client.get(url + suffix).status_code, 400)
        self.assertEqual(self.client.get(url.rsplit('/', 1)[0] + '/missing').status_code, 404)
        self.assertEqual(self.client.get(url.replace(self.job['id'], 'other-job')).status_code, 404)
        for admin, expected in ((None, 401), (False, 403)):
            client = self.runtime.app.test_client()
            if admin is not None:
                fixture.authenticate(client, admin=admin)
            response = client.get(url)
            self.assertEqual(response.status_code, expected)
            self.assertNotIn('response', response.json)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?', (self.job['project_id'],))
            work.commit()
        self.assertEqual(self.client.get(url).status_code, 404)
