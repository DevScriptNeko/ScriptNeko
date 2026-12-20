"""Disposable project data and synthetic providers only; no paid calls."""
from copy import deepcopy
from functools import partial
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

from scriptneko.domain import character_gender as protocol
from scriptneko.adapters.persistence import character_gender_schema as schema
from scriptneko.adapters.persistence import character_gender as repository
from scriptneko.services import character_gender as service_module
from scriptneko.adapters.http import character_gender as http

import test_plugin_app as fixture
from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS
from scriptneko.services.edits import Actor, EditError
from scriptneko.sdk import TranslationResponse


class Provider:
    def __init__(self):
        self.calls = []
        self.before_response = lambda row: None
        self.reply = None
        self.tokens = 12
        self.enabled = True

    def describe(self):
        return [dict(id='fixture', name='Owned mock', output_token_limit=True,
                     model_default='synthetic', model_editable=True)]

    def prepare(self, provider, model):
        if provider != 'fixture':
            raise EditError('input', 'Owned provider required')
        return dict(provider=provider, model=model or 'synthetic', timeout=5,
                    settings={}, version='1', implementation_hash='a' * 64, image_input=None)

    def check(self, plan):
        if not self.enabled:
            raise EditError('provider_changed', 'Owned provider disabled')

    def generate(self, row):
        self.check(row['payload']['provider_plan'])
        self.calls.append(deepcopy(row))
        self.before_response(row)
        reply = self.reply
        if isinstance(reply, Exception):
            raise reply
        if reply is None:
            reply = json.dumps(dict(gender='male', confidence='high', reason='Explicit fictional self-reference.',
                evidence=[dict(sample_id=row['payload']['samples'][0]['sample_id'], reason='The speaker says he is a father.')]))
        return TranslationResponse(reply, self.tokens)


class CharacterGenderProtocolTests(unittest.TestCase):
    def test_only_cited_truncated_support_forces_unknown_and_never_a_hint(self):
        full = dict(sample_id='e1', entry_id=1, document_id='a' * 32,
                    source='I am a mother.', truncated=False)
        uncited = full | dict(sample_id='e2', entry_id=2, truncated=True)
        for gender in ('male', 'female', 'nonbinary'):
            answer = json.dumps(dict(gender=gender, confidence='high', reason='Owned explicit reference.',
                evidence=[dict(sample_id='e1', reason='Owned support.')]))
            self.assertIsNotNone(protocol.response(answer, [full, uncited])['suggested_hint'])
            clipped = protocol.response(answer, [full | {'truncated': True}, uncited])
            self.assertEqual(clipped['gender'], 'unknown')
            self.assertIsNone(clipped['suggested_hint'])
            self.assertTrue(clipped['evidence'][0]['truncated'])

    def test_sql_nul_clipping_is_reported_in_both_sample_and_fresh_evidence(self):
        with sqlite3.connect(':memory:') as conn:
            conn.row_factory = sqlite3.Row
            conn.executescript('CREATE TABLE documents(id TEXT,project_id TEXT); '
                'CREATE TABLE translator_editor_entries(id INTEGER,document_id TEXT,revision INTEGER,speaker TEXT,source_text TEXT);')
            conn.execute('INSERT INTO documents VALUES (?,?)', ('doc', 'project'))
            conn.execute('INSERT INTO translator_editor_entries VALUES (?,?,?,?,?)',
                         (1, 'doc', 1, 'Alice', 'I am a mother.\0Hidden remainder.'))
            repo = repository.CharacterGenderRepository(conn)
            self.assertTrue(repo.samples('project', ['Alice'], 30)[0]['truncated'])
            self.assertTrue(repo.current_sample('project', 1)['truncated'])


class CharacterGenderTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.pid, self.did = fixture.document('Fixture', 'character-gender.json')
        self.runtime.editing.import_units(Actor(1), self.pid, self.did,
            [dict(unit_id=str(i), source_text=f'I am her father. Owned dialogue {i}.', target_text='', speaker='Alice') for i in range(45)]
            + [dict(unit_id='bob' + str(i), source_text='Other character.', target_text='', speaker='Bob') for i in range(3)])
        self.cid = uuid4().hex
        config = self.runtime.project_configuration.read(1, self.pid, admin=True)
        self.character = dict(id=self.cid, name='Alice', gender='N', desc='',
                              aliases=[], speakers=['Alice'], external_refs=[])
        self.config = self.runtime.project_configuration.update(1, self.pid,
            {'revision': config['revision'], 'characters': [self.character]})
        with self.runtime.project_work(write=True) as work:
            if not work.connection.execute("SELECT 1 FROM sqlite_master WHERE name='character_gender_checks'").fetchone():
                schema.character_gender_checks(work.connection, None)
            work.commit()
        self.provider, self.queue = Provider(), []
        self.limits = dict(DEFAULT_INSTALLATION_LIMITS)
        self.stopping = False
        self.service = service_module.CharacterGenderChecks(
            partial(repository.CharacterGenderWork, self.runtime.paths.database),
            self.runtime.project_configuration, self.provider,
            lambda fn, jid: self.queue.append((fn, jid)),
            budget_limits=lambda: dict(self.limits), stopping=lambda: self.stopping,
            clock=lambda: 1791806400.)
        self.runtime.character_gender = self.service
        if 'character_gender_v1' not in self.runtime.app.blueprints:
            self.runtime.app.register_blueprint(http.character_gender_bp)

    def body(self, **changes):
        return dict(operation_id=uuid4().hex, character_id=self.cid,
            configuration_revision=self.config['revision'], provider='fixture', model='',
            confirm_cost=True) | changes

    def start(self, body=None):
        return self.service.start(1, self.pid, body or self.body())['check']

    def finish(self, check):
        self.service.run(check['id'])
        return self.service.read(1, self.pid, check['id'])['check']

    def test_random_sample_is_unique_at_most_30_and_current_character_only(self):
        check = self.start()
        self.assertEqual(check['sample_count'], 30)
        result = self.finish(check)
        rows = self.provider.calls[0]['payload']['samples']
        self.assertEqual(len({row['entry_id'] for row in rows}), 30)
        self.assertTrue(all(row['speaker'] == 'Alice' and row['document_id'] == self.did for row in rows))
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(result['result']['suggested_hint'], 'M')
        saved = self.runtime.project_configuration.read(1, self.pid, admin=True)
        self.assertEqual(saved['characters'][0]['gender'], 'N')  # Never automatic writes.
        self.assertEqual(saved['revision'], self.config['revision'])

    def test_idempotency_and_busy_guards_never_duplicate_a_paid_call(self):
        body = self.body()
        first = self.start(body)
        self.assertEqual(self.start(body)['id'], first['id'])
        self.assertEqual(len(self.queue), 1)
        with self.assertRaises(EditError):
            self.start(self.body(operation_id=body['operation_id'], sample_limit=10))
        with self.assertRaises(EditError):
            self.start()
        self.finish(first)
        self.finish(first)
        self.assertEqual(self.start(body)['state'], 'completed')
        self.assertEqual(len(self.provider.calls), 1)

    def test_admin_and_module_permissions_precede_any_sampling_or_dispatch(self):
        self.runtime.projects.assign(1, self.pid, 2, roles=['translator'])
        with self.assertRaises(EditError):
            self.service.start(2, self.pid, self.body())
        modules = self.runtime.module_access.read(1, 'project', self.pid)
        self.runtime.module_access.update(1, 'project', self.pid,
            dict(operation_id=uuid4().hex, revision=modules['revision'],
                 modules=modules['modules'] | {'characters': False}))
        with self.assertRaises(EditError):
            self.start()
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.queue, [])

    def test_private_check_is_not_readable_via_other_project_or_account(self):
        check = self.start()
        other = self.runtime.projects.create(1, dict(name='Other', folder='Other', templates=['fixture'], engine='deepseek'))
        with self.assertRaises(EditError):
            self.service.read(1, other['id'], check['id'])
        with self.assertRaises(EditError):
            self.service.read(2, self.pid, check['id'])

    def test_confirmation_sample_count_and_configuration_revision_are_required(self):
        for changes in ({'confirm_cost': False}, {'sample_limit': 31}, {'sample_limit': True},
                        {'sample_limit': 0}, {'configuration_revision': '0' * 64},
                        {'character_id': uuid4().hex}):
            with self.subTest(changes=changes), self.assertRaises(EditError):
                self.start(self.body(**changes))
        self.assertEqual(self.provider.calls, [])

    def test_token_reservation_blocks_before_the_provider_call(self):
        self.limits.update(daily_tokens=1, monthly_tokens=1, account_daily_tokens=1, account_monthly_tokens=1)
        check = self.finish(self.start())
        self.assertEqual(check['state'], 'failed')
        self.assertEqual(check['error_code'], 'budget_request')
        self.assertEqual(self.provider.calls, [])

    def test_shared_call_limit_counts_this_feature_against_existing_ledger(self):
        self.limits.update(daily_calls=1, account_daily_calls=1)
        self.assertEqual(self.finish(self.start())['state'], 'completed')
        second = self.finish(self.start())
        self.assertEqual(second['error_code'], 'budget_calls')
        self.assertEqual(len(self.provider.calls), 1)
        with self.service.work() as work:
            self.assertEqual(work.assistant_limits.totals(self.service.clock(), uid=1)['daily_calls'], 1)

    def test_unknown_usage_and_transport_failure_keep_the_worst_case_reservation(self):
        self.provider.reply = TimeoutError('owned failure')
        check = self.finish(self.start())
        self.assertEqual(check['state'], 'uncertain')
        with self.service.work() as work:
            reservation = work.assistant_limits.reservation(check['id'])
        self.assertEqual(reservation['state'], 'unknown')
        self.assertGreater(reservation['charged_tokens'], 2048)
        self.assertFalse(check['usage_known'])

    def test_invalid_model_json_is_not_retried_and_reported_usage_is_still_charged(self):
        self.provider.reply = 'not json'
        body = self.body()
        check = self.finish(self.start(body))
        self.assertEqual(check['error_code'], 'response_invalid')
        self.assertEqual(self.start(body)['state'], 'failed')
        self.assertEqual(len(self.provider.calls), 1)
        with self.service.work() as work:
            self.assertEqual(work.assistant_limits.reservation(check['id'])['charged_tokens'], 12)

    def test_cancel_queued_prevents_dispatch_and_cancel_inflight_suppresses_publication(self):
        queued = self.start()
        self.service.cancel(1, self.pid, queued['id'])
        self.assertEqual(self.finish(queued)['state'], 'cancelled')
        self.assertEqual(self.provider.calls, [])
        self.provider.before_response = lambda row: self.service.cancel(1, self.pid, row['id'])
        check = self.finish(self.start())
        self.assertEqual(check['state'], 'cancelled')
        self.assertIsNone(check['result'])
        self.assertEqual(check['tokens_used'], 12)

    def test_changed_sample_or_character_invalidates_the_suggestion_after_call(self):
        def change(row):
            with self.service.work(write=True) as work:
                eid = row['payload']['samples'][0]['entry_id']
                work.connection.execute('UPDATE translator_editor_entries SET revision=revision+1 WHERE id=?', (eid,))
                work.commit()
        self.provider.before_response = change
        result = self.finish(self.start())
        self.assertEqual(result['error_code'], 'conflict')
        self.assertIsNone(result['result'])

    def test_completed_suggestion_is_stale_after_sample_edit_or_delete_without_configuration_change(self):
        for change in ('edit', 'delete'):
            check = self.finish(self.start())
            self.assertEqual(check['state'], 'completed')
            self.assertFalse(check['stale'])
            calls = len(self.provider.calls)
            with self.service.work(write=True) as work:
                row = work.character_gender.get(check['id'])
                eid = row['payload']['samples'][0]['entry_id']
                if change == 'edit':
                    work.connection.execute('UPDATE translator_editor_entries SET source_text=?,revision=revision+1 WHERE id=?',
                                            ('Changed owned original dialogue.', eid))
                else:
                    work.connection.execute('DELETE FROM translator_editor_entries WHERE id=?', (eid,))
                work.commit()
            self.assertEqual(self.runtime.project_configuration.read(1, self.pid, admin=True)['revision'], self.config['revision'])
            stale = self.service.read(1, self.pid, check['id'])['check']
            self.assertTrue(stale['stale'])
            self.assertEqual(len(self.provider.calls), calls)  # A stale read never rechecks with AI.

    def test_provider_change_and_application_shutdown_prevent_new_dispatch(self):
        check = self.start()
        self.provider.enabled = False
        self.assertEqual(self.finish(check)['error_code'], 'provider_changed')
        self.provider.enabled = True
        check = self.start()
        self.stopping = True
        self.assertEqual(self.finish(check)['error_code'], 'cancelled')
        self.assertEqual(self.provider.calls, [])

    def test_no_dialogues_is_an_unknown_result_with_no_call_or_reservation(self):
        config = self.runtime.project_configuration.update(1, self.pid,
            {'revision': self.config['revision'], 'characters': [self.character | dict(name='Unmatched', speakers=[])]})
        self.config = config
        check = self.start()
        self.assertEqual(check['state'], 'completed')
        self.assertEqual(check['sample_count'], 0)
        self.assertIsNone(check['result']['suggested_hint'])
        self.assertEqual(check['result']['reason_code'], 'no_dialogues')
        self.assertEqual(self.queue, [])
        with self.service.work() as work:
            self.assertIsNone(work.assistant_limits.reservation(check['id']))

    def test_unique_exact_unlinked_name_is_explicit_and_does_not_change_mapping(self):
        self.config = self.runtime.project_configuration.update(1, self.pid,
            {'revision': self.config['revision'], 'characters': [self.character | {'speakers': []}]})
        check = self.start()
        self.assertEqual(check['mapping'], 'exact_name_unlinked')
        self.assertEqual(check['sample_count'], 30)
        self.assertEqual(self.runtime.project_configuration.read(1, self.pid, admin=True)['characters'][0]['speakers'], [])

    def test_recovery_never_repeats_a_queued_or_dispatched_paid_job(self):
        queued = self.start()
        self.service.recover()
        self.assertEqual(self.finish(queued)['state'], 'failed')
        self.assertEqual(self.provider.calls, [])

    def test_protocol_rejects_extra_duplicate_or_out_of_sample_evidence(self):
        samples = [dict(sample_id='e1', entry_id=1, document_id='a' * 32, source='I am a mother.', truncated=False)]
        base = dict(gender='female', confidence='high', reason='Explicit self-reference.',
                    evidence=[dict(sample_id='e1', reason='Mother.')])
        for raw in (json.dumps(base | {'extra': 1}), '{"gender":"male","gender":"female"}',
                    json.dumps(base | {'evidence': [dict(sample_id='e2', reason='wrong')]}),
                    '\ud800', '[]', 'x' * (protocol.MAX_RESPONSE_BYTES + 1)):
            with self.assertRaises(EditError):
                protocol.response(raw, samples)
        for changes in ({'confidence': 'low'}, {'evidence': []}, {'gender': 'unknown'}):
            self.assertIsNone(protocol.response(json.dumps(base | changes), samples)['suggested_hint'])
        self.assertEqual(protocol.response(json.dumps(base | {'gender': 'nonbinary'}), samples)['suggested_hint'], 'N')

    def test_http_reuses_login_approval_and_rejects_anonymous_and_bad_csrf(self):
        client = self.runtime.app.test_client()
        endpoint = f'/api/v1/projects/{self.pid}/characters/ai-gender-checks'
        self.assertEqual(client.post(endpoint, json=self.body()).status_code, 401)
        fixture.authenticate(client)
        configured = client.get(endpoint + '/config')
        self.assertEqual(configured.status_code, 200, configured.json)
        self.assertFalse(configured.json['cost_approved'])
        self.assertEqual(client.post(endpoint, json=self.body(), headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        with client.session_transaction() as session:
            from hashlib import sha256
            session['ai_chat_cost_approval'] = sha256(session['auth_session'].encode('utf-8')).hexdigest()
        self.assertTrue(client.get(endpoint + '/config').json['cost_approved'])
        response = client.post(endpoint, json=self.body(confirm_cost=False))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['check']['state'], 'queued')
