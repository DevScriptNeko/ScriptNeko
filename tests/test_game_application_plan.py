"""Read-only application plans from disposable native imports, never real games."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator, ValidationError

import test_game_asset_imports as native
import test_plugin_app as host
from scriptneko.adapters.game_asset_exports import _application_files
from scriptneko.sdk import GameAssetError


class ApplicationPathTests(TestCase):
    def sources(self, names=('scene.int', 'image.int')):
        return [{'name': name, 'size': 4, 'sha256': sha256(name.encode()).hexdigest()} for name in names]

    def test_ambiguous_reserved_and_nonportable_destinations_fail_closed(self):
        sources = self.sources()
        bad = [
            ('../scene.int', 'image.int'), ('/scene.int', 'image.int'),
            ('C:/scene.int', 'image.int'), ('folder\\scene.int', 'image.int'),
            ('folder//scene.int', 'image.int'), ('folder/scene.int.', 'image.int'),
            ('CON.txt', 'image.int'), ('folder/scene.int\x00', 'image.int'),
            ('.scriptneko/scene.int', 'image.int'), ('data/.ScriptNeko-backup/image.int', 'image.int'),
            ('data/scene.int', 'DATA/SCENE.INT'), ('é.int', 'e\u0301.int'),
            ('data', 'data/image.int'), ('data/scene.int', 'data'),
            ('bad\ud800.int', 'image.int'),
        ]
        for paths in bad:
            with self.subTest(paths=repr(paths)), self.assertRaises(GameAssetError) as error:
                _application_files(sources, dict(zip(('scene.int', 'image.int'), paths, strict=True)))
            self.assertEqual(error.exception.code, 'lineage')

    def test_complete_source_identity_is_required_even_for_a_distinct_destination(self):
        for names in (('scene.int', 'SCENE.INT'), ('é.int', 'e\u0301.int'),
                      ('data', 'data/image.int'), ('.scriptneko-old', 'image.int')):
            with self.subTest(names=names), self.assertRaises(GameAssetError):
                _application_files(self.sources(names), dict(zip(names, ('one.int', 'two.int'), strict=True)))
        for sources, paths in [
            (self.sources(), {'scene.int': 'scene.int'}),
            (self.sources(), {'scene.int': 'scene.int', 'image.int': 'image.int', 'extra': 'extra'}),
            (self.sources() + [self.sources()[0]], {'scene.int': 'scene.int', 'image.int': 'image.int'}),
            ([], {}),
        ]:
            with self.subTest(sources=sources, paths=paths), self.assertRaises(GameAssetError):
                _application_files(sources, paths)

    def test_source_and_destination_paths_require_nfc_and_consistent_parent_casing(self):
        for sources, paths, message in (
            (self.sources(('e\u0301.int', 'image.int')), {'e\u0301.int': 'scene.int', 'image.int': 'image.int'}, 'Unicode NFC'),
            (self.sources(), {'scene.int': 'e\u0301/scene.int', 'image.int': 'image.int'}, 'Unicode NFC'),
            (self.sources(), {'scene.int': 'GameData/scene.int', 'image.int': 'gamedata/image.int'}, 'parent directory casing'),
            (self.sources(('GameData/scene.int', 'gamedata/image.int')),
             {'GameData/scene.int': 'scene.int', 'gamedata/image.int': 'image.int'}, 'parent directory casing'),
        ):
            with self.subTest(paths=paths), self.assertRaisesRegex(GameAssetError, message) as error:
                _application_files(sources, paths)
            self.assertEqual(error.exception.code, 'lineage')


class ApplicationPlanTests(host.AppTestCase):
    setUp = native.NativeImportTests.setUp
    post = native.NativeImportTests.post
    ready = native.NativeImportTests.ready

    def imported(self):
        response = self.post()
        self.assertEqual(response.status_code, 202, response.json)
        self.project_id = self.ready()['project']['id']
        self.url = f'/api/v1/projects/{self.project_id}/game-assets/application-plan'
        return self.project_id

    def validator(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-assets.openapi.json').read_text(encoding='utf-8'))
        return Draft202012Validator({'$ref': '#/components/schemas/ApplicationPlan',
                                    'components': document['components']})

    def test_browser_plan_is_complete_stable_read_only_and_conforms_to_strict_schema(self):
        self.imported()
        job_before = self.service._load(self.operation)
        files_before = {path.relative_to(self.service.root).as_posix() for path in self.service.root.rglob('*')}
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        plan = response.json
        self.validator().validate(plan)
        self.assertEqual(set(plan), {'schema_version', 'project_id', 'source_import_id', 'fingerprint', 'files'})
        self.assertEqual((plan['schema_version'], plan['project_id'], plan['source_import_id']),
                         (1, self.project_id, self.operation))
        expected = [{'name': name, 'path': name, 'size': len(raw), 'sha256': sha256(raw).hexdigest()}
                    for name, raw in sorted(self.inputs.items())]
        self.assertEqual(plan['files'], expected)
        unsigned = {key: value for key, value in plan.items() if key != 'fingerprint'}
        digest = sha256(json.dumps(unsigned, sort_keys=True, ensure_ascii=False,
                                  separators=(',', ':')).encode('utf-8')).hexdigest()
        self.assertEqual(plan['fingerprint'], digest)
        self.assertEqual(self.client.get(self.url).json, plan)
        self.assertEqual(self.service._load(self.operation), job_before)
        self.assertEqual({path.relative_to(self.service.root).as_posix() for path in self.service.root.rglob('*')}, files_before)
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(plan))
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        for invalid in (plan | {'root': '/private'}, plan | {'files': [expected[0] | {'root': '/private'}]}):
            with self.assertRaises(ValidationError):
                self.validator().validate(invalid)

    def test_browser_plan_preserves_nested_unicode_source_names(self):
        names = ('game/日本語/scene.int', 'data/画像/image.int')
        self.inputs = dict(zip(names, self.inputs.values(), strict=True))
        self.profile = replace(self.profile, profile_id='fixture:nested-plan', sources=tuple(
            replace(source, name=name) for name, source in zip(names, self.profile.sources, strict=True)))
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values['profile_id'] = self.profile.profile_id
        self.imported()
        plan = self.client.get(self.url).json
        self.validator().validate(plan)
        self.assertEqual({item['path'] for item in plan['files']}, set(names))
        self.assertTrue(all(item['path'] == item['name'] for item in plan['files']))

    def library_job(self, paths=None):
        job = self.service._load(self.operation)
        paths = paths or {name: 'gameData/' + name for name in self.inputs}
        job.update(source_transport='library', local_source={
            'api_version': 1, 'selection_id': uuid4().hex,
            # This private path deliberately does not exist: plan reads metadata,
            # never reopens an installed source folder or accesses game bytes.
            'root': str(self.runtime.paths.root / 'never-open-this-installation'),
            'store': 'epic', 'store_id': 'private-library-fixture',
            'files': [{'name': name, 'relative_path': paths[name],
                       'identity': {'volume_id': '1', 'file_id': name, 'size': len(raw), 'mtime_ns': 1},
                       'size': len(raw), 'sha256': sha256(raw).hexdigest()}
                      for name, raw in self.inputs.items()]})
        self.service._save(job)
        return job

    def test_library_plan_preserves_original_relative_mapping_without_private_root_or_live_file_access(self):
        self.imported()
        browser = self.client.get(self.url).json
        job = self.library_job()
        with patch('scriptneko.game_library.paths.open_readonly', side_effect=AssertionError('Installed game was opened')):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        plan = response.json
        self.validator().validate(plan)
        self.assertEqual({item['name']: item['path'] for item in plan['files']},
                         {name: 'gameData/' + name for name in self.inputs})
        self.assertNotEqual(browser['fingerprint'], plan['fingerprint'])
        encoded = json.dumps(plan)
        for private in (job['local_source']['root'], job['local_source']['selection_id'], 'file_id', 'private-library-fixture'):
            self.assertNotIn(private, encoded)

    def test_invalid_library_provenance_mapping_and_transport_are_rejected(self):
        self.imported()
        for destinations in (
            {'scene.int': 'data/shared', 'image.int': 'DATA/SHARED'},
            {'scene.int': 'data', 'image.int': 'data/image.int'},
            {'scene.int': '.ScriptNeko/scene.int', 'image.int': 'image.int'},
            {'scene.int': '../scene.int', 'image.int': 'image.int'},
        ):
            with self.subTest(paths=destinations):
                self.library_job(destinations)
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, 409, response.json)
                self.assertEqual(response.json['code'], 'lineage')
        job = self.library_job()
        job['local_source']['files'][0]['sha256'] = 'a' * 64
        self.service._save(job)
        response = self.client.get(self.url)
        self.assertEqual((response.status_code, response.json['code']), (409, 'lineage'))
        job['source_transport'] = 'unknown'
        self.service._save(job)
        response = self.client.get(self.url)
        self.assertEqual((response.status_code, response.json['code']), (409, 'lineage'))

    def test_library_plan_rejects_non_nfc_and_inconsistent_parent_casing_without_changing_import(self):
        self.imported()
        for paths, message in (
            ({'scene.int': 'e\u0301/scene.int', 'image.int': 'image.int'}, 'Unicode NFC'),
            ({'scene.int': 'GameData/scene.int', 'image.int': 'gamedata/image.int'}, 'parent directory casing'),
        ):
            with self.subTest(paths=paths):
                job = self.library_job(paths)
                response = self.client.get(self.url)
                self.assertEqual((response.status_code, response.json['code']), (409, 'lineage'))
                self.assertIn(message, response.json['error'])
                self.assertEqual(self.service._load(self.operation), job)
                self.assertEqual(self.service._load(self.operation)['state'], 'ready')

    def test_project_native_binding_and_publication_are_validated_before_exposing_a_plan(self):
        self.imported()
        job = self.service._load(self.operation)
        job['intent']['target_locale'] = 'de'
        self.service._save(job)
        response = self.client.get(self.url)
        self.assertEqual((response.status_code, response.json['code']), (409, 'lineage'))
        job['intent']['target_locale'] = 'pl'
        self.service._save(job)
        publication = self.service._directory(self.operation) / 'publication.json'
        publication.write_text('{"documents":{},"images":{}}', encoding='utf-8')
        response = self.client.get(self.url)
        self.assertEqual((response.status_code, response.json['code']), (409, 'lineage'))

    def test_admin_authentication_and_project_authority_precede_plan_disclosure(self):
        self.imported()
        anonymous = self.runtime.app.test_client()
        self.assertEqual(anonymous.get(self.url).status_code, 401)
        member = self.runtime.app.test_client()
        host.authenticate(member, admin=False)
        self.assertEqual(member.get(self.url).status_code, 403)
        missing = self.client.get(f'/api/v1/projects/{uuid4().hex}/game-assets/application-plan')
        self.assertEqual(missing.status_code, 404, missing.json)
        other_id = host.data().user('application-plan-admin', 'disposable-password', 'admin')
        other = self.runtime.app.test_client()
        with other.session_transaction() as session:
            session.update(host.seed_session(host.credential_user(other_id)))
        # Project authority, rather than historical import owner, controls access.
        response = other.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        self.validator().validate(response.json)

    def test_plan_endpoint_rejects_query_parameters_bodies_and_unready_native_sources(self):
        self.imported()
        for url, kwargs in ((self.url + '?path=anything', {}),
                            (self.url, {'json': {'path': 'C:/arbitrary'}}),
                            (self.url, {'data': b' ', 'content_type': 'text/plain'})):
            with self.subTest(url=url, kwargs=kwargs):
                response = self.client.get(url, **kwargs)
                self.assertEqual((response.status_code, response.json['code']), (400, 'invalid'))
        job = self.service._load(self.operation)
        job['state'] = 'failed'
        self.service._save(job)
        response = self.client.get(self.url)
        self.assertEqual((response.status_code, response.json['code']), (400, 'not_ready'))
