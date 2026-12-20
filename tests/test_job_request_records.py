"""Actual queue snapshots are hydrated before dispatch and safe bounded retries."""
from copy import deepcopy
from dataclasses import replace
import json
from unittest.mock import patch

import test_plugin_app as fixture
from fixture_data import fixture_source
from scriptneko.adapters.persistence.jobs import JobRepository
from scriptneko.adapters.provider_request_records import request_from_record, request_to_record
from scriptneko.sdk import PluginError, TranslationResponse
from tests.test_provider_request_records import image


class QueuedRequestRecordTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.jobs = self.runtime.jobs
        self.now = 1000.0
        self.jobs.clock = lambda: self.now
        self.path = self.runtime.paths.projects / 'Fixture/record.json'
        self.path.write_text('{"entries":[{"id":"1","text":"Hello"}]}', encoding='utf-8')
        self.job = self.jobs.create_file(*fixture_source(self.runtime, self.path),
                                         {'BATCH_SIZE': 10, 'TIMEOUT_SECONDS': 123}, 'fixture', 1)

    def snapshot(self):
        with self.jobs.work() as work:
            return deepcopy(JobRepository(work.connection).batches(self.job['id'])[0])

    def store(self, batch):
        with self.jobs.work(write=True) as work:
            work.connection.execute('UPDATE translation_batches SET snapshot=? WHERE id=?',
                                    (json.dumps(batch['snapshot']), batch['id']))
            work.commit()

    def complete(self):
        for _ in range(10):
            result = self.jobs.run_once(self.job['id'])
            if result is not None and result['state'] not in {'queued', 'running'}:
                return result
        self.fail('Offline queue request did not complete')

    def test_queued_json_text_request_dispatches_and_commits_through_real_runner(self):
        batch = self.snapshot()
        self.assertEqual(batch['snapshot']['request']['images'], [])
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('1::Saved')) as provider:
            result = self.complete()
        self.assertEqual(result['state'], 'completed', result)
        request = provider.call_args.args[1]
        self.assertEqual(request.images, ())
        self.assertEqual(request.actor_id, 1)
        self.assertEqual(request.timeout, 123)
        self.assertEqual(request.user, batch['snapshot']['request']['user'])
        self.assertEqual(request.system, batch['snapshot']['request']['system'])
        self.assertEqual(provider.call_count, 1)

    def test_bounded_retry_hydrates_image_dto_without_changing_frozen_request(self):
        batch = self.snapshot()
        original = replace(request_from_record(batch['snapshot']['request']), images=(image(),), max_output_tokens=256)
        batch['snapshot']['request'] = request_to_record(original)
        frozen = deepcopy(batch['snapshot']['request'])
        self.store(batch)
        calls = []

        def provider(_name, request, _config):
            calls.append(request)
            if len(calls) == 1:
                raise PluginError('Offline rate limit fixture', code='rate_limit', retryable=True)
            return TranslationResponse('1::Saved after retry')

        with patch.object(self.runtime.plugins, 'generate', side_effect=provider):
            first = self.jobs.run_once(self.job['id'])
            self.assertEqual(first['state'], 'queued', first)
            self.now += 1000
            self.assertEqual(self.complete()['state'], 'completed')
        self.assertEqual(len(calls), 2)
        self.assertEqual([call.attempt for call in calls], [0, 1])
        for call in calls:
            self.assertEqual(replace(call, actor_id=original.actor_id, attempt=original.attempt), original)
            self.assertEqual(call.actor_id, 1)
            self.assertEqual(call.max_output_tokens, 256)
        self.assertEqual(self.snapshot()['snapshot']['request'], frozen)

    def test_unknown_record_property_fails_before_any_provider_call(self):
        batch = self.snapshot()
        batch['snapshot']['request']['project'] = 'retired-folder-alias'
        self.store(batch)
        with patch.object(self.runtime.plugins, 'generate') as provider:
            result = self.jobs.run_once(self.job['id'])
        self.assertEqual(result['state'], 'failed', result)
        self.assertEqual(result['error_code'], 'input')
        provider.assert_not_called()
        self.assertNotIn('retired-folder-alias', result['error_message'])

    def test_valid_but_foreign_snapshot_identity_never_changes_provider_invocation_scope(self):
        batch = self.snapshot()
        with self.jobs.work() as work:
            row = JobRepository(work.connection).get(self.job['id'])
        for field, value in (('project_id', 'f' * 32), ('batch_id', 'e' * 32),
                             ('file_key', 'other.json'), ('surface', 'ai_team'), ('actor_id', 2)):
            bad = deepcopy(batch)
            bad['snapshot']['request'][field] = value
            with self.subTest(field=field), patch.object(self.runtime.plugins, 'generate') as provider:
                from scriptneko.services.jobs import JobError
                with self.assertRaises(JobError) as caught:
                    self.jobs.execute(row, bad, 1)
                self.assertEqual(caught.exception.code, 'source_changed')
                provider.assert_not_called()
