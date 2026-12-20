"""Real parsed source labels in disposable projects; no external metadata calls."""

import json
import os
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator
from werkzeug.test import EnvironBuilder

import test_plugin_app as fixture
from scriptneko.formats.contracts import Document, Unit
from scriptneko.services.recipes import RecipeError


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, 'Fixture', 1)
        self.pid = fixture.project_id()
        self.base = '/api/v1/projects/' + self.pid + '/speaker-discovery'
        self.folder = self.runtime.paths.projects / 'Fixture'
        self.recipe = self.runtime.recipes.get(1, 'fixture')['template']
        self.recipe['config']['mapping']['speaker'] = {'pointer': '/speaker'}
        self.save_recipe(self.recipe)
        self.write('a.json', [('1', 'Hello', 'Alice'), ('2', 'Long hello', 'Alice'),
                              ('3', 'Narration', ''), ('4', 'No declared speaker', None),
                              ('5', 'Exact space label', ' Alice ')])
        self.write('b.json', [('1', 'こんにちは', 'アリス'), ('2', 'Bye', 'Alice')])
        self.expected = self.runtime.project_configuration.read(1, self.pid, admin=True)['revision']

    def write(self, name, units):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'entries': [dict(id=key, text=text, speaker=speaker)
                                                 for key, text, speaker in units]}, ensure_ascii=False), encoding='utf-8')

    def save_recipe(self, recipe):
        try:
            current = self.runtime.recipes.get(1, recipe['name'])['revision']
        except RecipeError:
            current = None
        return self.runtime.recipes.execute(1, dict(recipe=recipe, revision=current, operation_id=uuid4().hex))

    def request(self, client=None, body=None, **kwargs):
        return (client or self.admin).post(self.base, json=body if body is not None else dict(
            recipe_names=['fixture'], expected_revision=self.expected), **kwargs)

    def tables(self):
        with self.runtime.edit_work() as work:
            return {name: [tuple(row) for row in work.connection.execute('SELECT * FROM ' + name)]
                    for name in ['projects', 'documents', 'document_import_plans', 'document_baselines',
                                 'translator_editor_entries', 'translator_editor_history', 'character_portraits']}

    def test_real_labels_counts_samples_and_narrator_are_read_only(self):
        before = self.tables()
        with patch.object(self.runtime.transfers, 'preview', side_effect=AssertionError('No import preview')):
            response = self.request()
        self.assertEqual(response.status_code, 200, response.json)
        result = response.json
        rows = {row['speaker']: row for row in result['speakers']}
        self.assertEqual(set(rows), {'', ' Alice ', 'Alice', 'アリス'})
        self.assertEqual(rows['Alice']['count'], 3)
        self.assertEqual(rows['Alice']['file_count'], 2)
        self.assertEqual([sample['source'] for sample in rows['Alice']['samples']], ['Hello', 'Long hello', 'Bye'])
        self.assertEqual(rows['']['count'], 1)
        self.assertEqual(result['summary'], dict(files_total=2, files_parsed=2, files_failed=0,
                                               dialogues_total=7, unknown_speaker_dialogues=1))
        self.assertEqual(before, self.tables())
        self.assertEqual(result, self.request().json)
        schema = json.loads((fixture.ROOT / 'schemas/speaker-discovery.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema | {'$ref': '#/components/schemas/DiscoveryResponse'}).validate(result)

    def test_selected_recipes_are_previewed_before_persisting_project_assignments(self):
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(self.pid, {'templates': [], 'status': 'draft'})
            work.commit()
        self.expected = self.runtime.project_configuration.read(1, self.pid, admin=True)['revision']
        result = self.request()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json['summary']['dialogues_total'], 7)
        self.assertEqual(self.runtime.projects.get(1, self.pid)['templates'], [])

    def test_sources_and_recipe_changes_reject_stale_inventory(self):
        first = self.request().json
        body = dict(recipe_names=['fixture'], expected_revision=self.expected,
                    expected_source_revision=first['source_revision'])
        self.assertEqual(self.request(body=body).status_code, 200)
        self.write('a.json', [('changed', 'Changed', 'Bob')])
        changed = self.request(body=body)
        self.assertEqual(changed.status_code, 409, changed.json)
        fresh = self.request().json
        self.assertNotEqual(fresh['source_revision'], first['source_revision'])
        self.recipe['config']['mapping']['speaker'] = {'pointer': '/missing_speaker'}
        self.save_recipe(self.recipe)
        self.assertEqual(self.request(body=body | {'expected_source_revision': fresh['source_revision']}).status_code, 409)
        self.assertEqual(self.request().json['speakers'], [])

    def test_configuration_and_authority_are_rechecked_after_parsing(self):
        original = self.runtime.speaker_discovery.sources
        def change_configuration(*args):
            result = original(*args)
            before = self.runtime.project_configuration.read(1, self.pid, admin=True)
            self.runtime.project_configuration.update(1, self.pid, dict(revision=before['revision'], story_context='Concurrent edit'))
            return result
        with patch.object(self.runtime.speaker_discovery, 'sources', side_effect=change_configuration):
            response = self.request()
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(self.request().status_code, 409)

    def test_revoked_admin_is_not_allowed_to_receive_parsed_inventory(self):
        original = self.runtime.speaker_discovery.sources
        def revoke(*args):
            result = original(*args)
            fixture.data().active(1, False)
            return result
        with patch.object(self.runtime.speaker_discovery, 'sources', side_effect=revoke):
            response = self.request()
        self.assertEqual(response.status_code, 403, response.json)
        self.assertNotIn('speakers', response.json)

    def test_ambiguous_formats_and_failed_files_are_explicit_without_partial_counts(self):
        second = self.recipe | {'name': 'second'}
        self.save_recipe(second)
        ambiguous = self.request(body=dict(recipe_names=['fixture', 'second'], expected_revision=self.expected))
        self.assertEqual(ambiguous.status_code, 200, ambiguous.json)
        self.assertEqual(ambiguous.json['speakers'], [])
        self.assertEqual(ambiguous.json['summary']['files_failed'], 2)
        self.assertEqual(ambiguous.json['files'][0]['code'], 'ambiguous_recipe')
        self.assertEqual(ambiguous.json['files'][0]['recipes'], ['fixture', 'second'])
        (self.folder / 'bad.json').write_text('Malformed source')
        result = self.request().json
        self.assertEqual(result['summary']['files_failed'], 1)
        self.assertEqual(result['summary']['dialogues_total'], 7)
        self.assertNotIn('Malformed source', json.dumps(result))

    def test_exact_inventory_ignores_outputs_metadata_and_existing_database_labels(self):
        self.write('output/translated.json', [('1', 'Translated', 'Output label')])
        self.write('glossary.csv', [('1', 'Not dialogue metadata', 'Metadata label')])
        before = self.request().json
        self.assertEqual(before['summary']['files_total'], 2)
        document = fixture.data().document('Fixture', 'old-source.json')[1]
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('INSERT INTO translator_editor_entries(document_id,unit_id,source_text,speaker,unit_order) VALUES (?,?,?,?,?)',
                                    (document, 'old', 'Historical', 'Old indexed label', 0))
            work.commit()
        self.assertEqual(before, self.request().json)

    def test_admin_csrf_same_origin_and_strict_request_are_required(self):
        self.assertEqual(self.request(self.member).status_code, 403)
        self.assertEqual(self.request(self.guest).status_code, 401)
        self.assertEqual(self.request(headers={'X-CSRF-Token': ''}).status_code, 403)
        self.assertEqual(self.request(headers={'Origin': 'https://foreign.invalid'}).status_code, 403)
        for body in [[], {}, {'recipe_names': ['fixture']}, {'recipe_names': ['fixture'] * 2, 'expected_revision': self.expected},
                     {'recipe_names': ['unknown'], 'expected_revision': self.expected},
                     {'recipe_names': [], 'expected_revision': self.expected},
                     {'recipe_names': ['fixture'], 'expected_revision': 'A' * 64},
                     {'recipe_names': ['fixture'], 'expected_revision': self.expected, 'folder': 'Other'},
                     {'recipe_names': ['fixture'], 'expected_revision': self.expected, 'expected_source_revision': None}]:
            self.assertEqual(self.request(body=body).status_code, 400, body)
        self.assertEqual(self.request(query_string={'extra': '1'}).status_code, 400)
        self.assertEqual(self.admin.get(self.base).status_code, 405)

    def test_byte_file_dialogue_response_limits_and_busy_slots_release(self):
        for target, name, value in [('scriptneko.adapters.speaker_sources', 'MAX_FILES', 1),
                                    ('scriptneko.adapters.speaker_sources', 'MAX_FILE_BYTES', 20),
                                    ('scriptneko.adapters.speaker_sources', 'MAX_TOTAL_BYTES', 100),
                                    ('scriptneko.services.speaker_discovery', 'MAX_DIALOGUES', 2),
                                    ('scriptneko.services.speaker_discovery', 'MAX_RESPONSE_BYTES', 10)]:
            with patch(target + '.' + name, value):
                self.assertEqual(self.request().status_code, 413, name)
        service = self.runtime.speaker_discovery
        service.slots.acquire(); service.slots.acquire()
        try:
            self.assertEqual(self.request().status_code, 503)
        finally:
            service.slots.release(); service.slots.release()
        self.assertEqual(self.request().status_code, 200)

    def test_body_limits_apply_before_json_decode_even_without_content_length(self):
        oversized = json.dumps(dict(recipe_names=['fixture'], expected_revision=self.expected, padding='x' * (256 * 1024))).encode()
        self.assertEqual(self.admin.post(self.base, data=oversized, content_type='application/json').status_code, 413)
        with self.admin.session_transaction() as session:
            token = session['csrf_token']
        name = self.app.config['SESSION_COOKIE_NAME']
        builder = EnvironBuilder(path=self.base, method='POST', data=oversized,
                                 content_type='application/json', headers={
                                     'X-CSRF-Token': token, 'Cookie': name + '=' + self.admin.get_cookie(name).value})
        self.addCleanup(builder.close)
        environ = builder.get_environ()
        environ.pop('CONTENT_LENGTH')
        environ['wsgi.input_terminated'] = True
        result = self.app.response_class.from_app(self.app, environ)
        self.assertEqual(result.status_code, 413, result.json)
        self.assertEqual(result.json['code'], 'too_large')

    def test_changed_source_during_parse_rejects_snapshot(self):
        registry = self.runtime.templates.registry
        original = registry.parse
        changed = False
        def replace_source(identity, raw, config):
            nonlocal changed
            result = original(identity, raw, config)
            if not changed:
                changed = True
                self.write('a.json', [('one', 'Concurrent file change', 'Changed')])
            return result
        with patch.object(registry, 'parse', side_effect=replace_source):
            result = self.request()
        self.assertEqual(result.status_code, 409, result.json)

    def test_rehash_detects_same_size_changes_with_restored_timestamps(self):
        registry = self.runtime.templates.registry
        original = registry.parse
        changed = False
        def restore_timestamp(identity, raw, config):
            nonlocal changed
            result = original(identity, raw, config)
            if not changed:
                changed = True
                path = self.folder / 'a.json'
                before = path.stat()
                value = path.read_bytes().replace(b'Hello', b'Hallo')
                path.write_bytes(value)
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            return result
        with patch.object(registry, 'parse', side_effect=restore_timestamp):
            result = self.request()
        self.assertEqual(result.status_code, 409, result.json)

    def test_linked_source_paths_fail_closed(self):
        target = self.runtime.paths.root / 'outside.json'
        target.write_text('{"entries":[{"id":"private","text":"Secret","speaker":"Private"}]}')
        linked = self.folder / 'linked.json'
        try:
            linked.symlink_to(target)
        except OSError:
            self.skipTest('This Windows account cannot create symlinks')
        result = self.request()
        self.assertEqual(result.status_code, 400, result.json)
        self.assertNotIn('Private', result.get_data(as_text=True))

    def test_invalid_plugin_speaker_contract_never_partially_counts_a_file(self):
        registry = self.runtime.templates.registry
        original = registry.parse
        def corrupt(identity, raw, config):
            result = original(identity, raw, config)
            return Document(identity, raw, (Unit('ok', 'Hello', speaker='Alice'),
                                             Unit('bad', 'Bad', speaker='x' * 513)), result.state)
        with patch.object(registry, 'parse', side_effect=corrupt):
            result = self.request().json
        self.assertEqual(result['speakers'], [])
        self.assertEqual(result['summary']['dialogues_total'], 0)
        self.assertTrue(all(row['code'] == 'speaker' for row in result['files']))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
