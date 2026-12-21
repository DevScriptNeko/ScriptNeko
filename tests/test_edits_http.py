"""Real HTTP writes share policy, validators and conditional transaction."""
from fixture_data import fixture_project_id

from fixture_data import insert_entry
from memory_fixture import suggest_memory
from unittest.mock import patch
from uuid import uuid4
import json
import test_plugin_app as fixture
from scriptneko.services.edits import EditError


class EditsHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = fixture.application.app.test_client()
        fixture.authenticate(self.client)
        with fixture.data().connection() as conn:
            insert_entry(conn, 'Fixture', 'a.json', id=1, unit_id='54.660', source_text='Hello', target_text='Cześć')
            insert_entry(conn, 'Fixture', 'a.json', id=2, unit_id='54.661', source_text='Bye', target_text='Pa')

    def body(self, identity=1, text='New', revision=0):
        return {'id':identity,'content':text,'expected_revision':revision,'operation_id':uuid4().hex}

    def test_two_browsers_and_native_share_revisions_and_author(self):
        a = fixture.patch_entry(self.client, 'Fixture', self.body())
        self.assertEqual(a.status_code, 200, a.json)
        other = fixture.application.app.test_client()
        fixture.authenticate(other)
        b = fixture.patch_entry(other, 'Fixture', self.body(text='Stale'))
        self.assertEqual(b.status_code, 409)
        self.assertEqual(b.json['current']['target_text'], 'New')
        token = fixture.application.device_credentials.issue(1, fixture.project_id('Fixture'), 'native')
        native = fixture.application.app.test_client()
        stale = fixture.patch_native(native, 'Fixture', self.body(), headers={'Authorization':'Bearer '+token})
        self.assertEqual(stale.status_code, 409)
        saved = fixture.patch_native(native, 'Fixture', self.body(text='Native', revision=1), headers={'Authorization':'Bearer '+token})
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json['entries'][0]['revision'], 2)

    def test_legacy_client_without_revision_is_rejected_instead_of_overwriting(self):
        response = fixture.patch_entry(self.client, 'Fixture', {'id':1,'content':'old client'})
        self.assertEqual(response.status_code, 428)
        self.assertEqual(fixture.stored_entry(1)['target_text'], 'Cześć')

    def test_bulk_preview_detects_intervening_changes_without_partial_write(self):
        preview = fixture.batch_preview(self.client,'Fixture',find_text='.',replace_with_text='X',use_regex=True).json
        fixture.patch_entry(self.client, 'Fixture', self.body(2, 'Changed'))
        applied = self.client.post(fixture.batch_url('Fixture','replace','apply'),json={'edits':preview['edits'],'operation_id':uuid4().hex})
        self.assertEqual(applied.status_code, 409)
        self.assertEqual(fixture.stored_entry(1)['revision'], 0)

    def test_only_a_validator_veto_after_receipt_lookup_rejects_the_operation(self):
        body = self.body()
        committed = self.body(2)
        saved = fixture.patch_entry(self.client, 'Fixture', committed)
        with patch.object(self.runtime.edits, 'validate', side_effect=EditError('invalid', 'fixture veto')):
            failed = fixture.patch_entry(self.client, 'Fixture', body)
            self.assertEqual(failed.status_code, 400)
            self.assertEqual(failed.json['rejected_operation_id'], body['operation_id'])
            malformed = fixture.patch_entry(self.client, 'Fixture', body | {'content': 42})
            self.assertEqual(malformed.status_code, 400)
            self.assertNotIn('rejected_operation_id', malformed.json)
            replay = fixture.patch_entry(self.client, 'Fixture', committed)
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(replay.json, saved.json)
        self.assertEqual(fixture.stored_entry(1)['revision'], 0)

    def test_native_review_bulk_and_copy_invoke_the_shared_validator(self):
        token = fixture.application.device_credentials.issue(1, fixture.project_id('Fixture'), 'native')
        bulk = fixture.batch_preview(self.client,'Fixture',find_text='Cześć',replace_with_text='X').json['edits']
        copy = fixture.batch_preview(self.client,'Fixture','copy-source',only_empty=False).json['edits']
        with patch.object(self.runtime.edits, 'validate', side_effect=EditError('invalid','fixture veto')) as validate:
            self.assertEqual(fixture.patch_entry(self.client,'Fixture',self.body()).status_code,400)
            requests = [
                        (fixture.batch_url('Fixture','replace','apply'), {'edits':bulk,'operation_id':uuid4().hex}),
                        (fixture.batch_url('Fixture','copy-source','apply'), {'edits':copy,'operation_id':uuid4().hex}),
                        (fixture.review_edit_url('Fixture',1), {'edits':[{'id':1,'target_text':'X','expected_revision':0}],'operation_id':uuid4().hex})]
            for path, body in requests:
                response = self.client.post(path, json=body)
                self.assertEqual(response.status_code, 400, response.json)
            response = fixture.patch_native(self.client, 'Fixture', self.body(), headers={'Authorization':'Bearer '+token})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(validate.call_count, 5)
        self.assertEqual(fixture.stored_entry(1)['revision'], 0)

    def test_export_failure_retains_commit_and_event_for_retry(self):
        with patch.object(self.runtime.edit_exporter, 'receive_many', side_effect=RuntimeError('synthetic disk failure')):
            response = fixture.patch_entry(self.client, 'Fixture', self.body())
        self.assertEqual(response.status_code, 200)
        with self.runtime.edit_work() as work:
            self.assertIsNone(work.connection.execute('SELECT delivered_at FROM edit_outbox').fetchone()[0])
        self.runtime.editing.deliver()
        with self.runtime.edit_work() as work:
            self.assertIsNotNone(work.connection.execute('SELECT delivered_at FROM edit_outbox').fetchone()[0])

    def test_memory_cache_is_current_even_when_outbox_delivery_is_unavailable(self):
        self.assertEqual(suggest_memory('Fixture', 'HELLO'), [])
        with patch.object(self.runtime.editing, 'observe', side_effect=RuntimeError('offline')):
            fixture.patch_entry(self.client, 'Fixture', self.body(text='Fresh memory'))
        self.assertEqual(suggest_memory('Fixture', 'HELLO')[0]['target_text'], 'Fresh memory')

    def source_file(self):
        path = self.runtime.paths.projects / 'Fixture/a.json'
        path.write_text(json.dumps({'metadata':{'keep':42},'entries':[{'id':'54.660','text':'Hello','flag':True},{'id':'54.661','text':'Bye'}]}), encoding='utf-8')
        return path

    def test_atomic_export_preserves_other_output_values_and_supports_clearing(self):
        source = self.source_file()
        original = source.read_bytes()
        output = source.parent / 'output/a.json'
        output.parent.mkdir(exist_ok=True)
        data = json.loads(original); data['entries'][1]['text'] = 'Existing output'
        output.write_text(json.dumps(data), encoding='utf-8')
        fixture.patch_entry(self.client, 'Fixture', self.body(text='Changed'))
        exported = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual([e['text'] for e in exported['entries']], ['Changed','Existing output'])
        self.assertEqual(exported['metadata'], {'keep':42})
        self.assertTrue(exported['entries'][0]['flag'])
        fixture.patch_entry(self.client, 'Fixture', self.body(text='', revision=1))
        self.assertEqual(json.loads(output.read_text(encoding='utf-8'))['entries'][0]['text'], '')
        self.assertEqual(source.read_bytes(), original)

    def run_ai(self, response):
        self.source_file()
        with patch.object(self.runtime.jobs, 'execute', side_effect=response) as provider:
            submitted = self.client.post(f'/api/v1/projects/{fixture.project_id()}/translation-jobs', json={
                'file_key': 'a.json', 'action': 'create', 'previous_job_id': None,
                'revision': None, 'confirm_retry': False, 'operation_id': uuid4().hex,
            })
            result = submitted.json
            if submitted.status_code == 200:
                self.runtime.jobs.clock = lambda: 1000.0
                for step in range(4):
                    self.runtime.jobs.clock = lambda step=step: 1000.0 + 301 * step
                    result = self.runtime.jobs.run_once(submitted.json['job']['id'])
                    if result['state'] != 'queued':
                        break
                else:
                    self.fail('Fixture job did not finish')
        return provider, result

    def test_ai_cannot_overwrite_a_manual_edit_made_during_provider_call(self):
        def respond(*args, **kwargs):
            fixture.patch_entry(self.client, 'Fixture', self.body(text='Manual'))
            return {'54.660':'AI late','54.661':'AI other'}
        _, result = self.run_ai(respond)
        self.assertEqual(result['error_code'], 'conflict')
        self.assertEqual(fixture.stored_entry(1)['target_text'], 'Manual')
        self.assertEqual(fixture.stored_entry(2)['revision'], 0)

    def test_ai_refuses_changed_source_before_calling_provider(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET source_text='Different imported source' WHERE id=1")
            work.commit()
        provider, result = self.run_ai(lambda *a, **k: {'54.660':'Wrong'})
        provider.assert_not_called()
        self.assertEqual(result['code'], 'source_changed')
        self.assertEqual(fixture.stored_entry(1)['revision'], 0)

    def test_ai_export_failure_is_pending_and_resume_does_not_call_provider_again(self):
        with patch.object(self.runtime.edit_exporter, 'receive_many', side_effect=RuntimeError('synthetic disk failure')):
            _, result = self.run_ai(lambda *a, **k: {'54.660':'AI first','54.661':'AI second'})
        self.assertEqual(result['state'], 'export_pending')
        self.assertFalse((self.runtime.paths.projects / 'Fixture/a.json.done').exists())
        now = self.runtime.jobs.clock() + 10
        with patch.object(self.runtime.jobs, 'execute') as provider, \
                patch.object(self.runtime.jobs, 'clock', return_value=now):
            result = self.runtime.jobs.run_once(result['id'])
        provider.assert_not_called()
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(self.runtime.jobs.latest(fixture_project_id(self.runtime, 'Fixture'), 'a.json')['state'], 'completed')
