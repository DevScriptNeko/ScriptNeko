"""Disposable local metadata/handle intake through the normal native pipeline."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from threading import Condition, Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as host
import test_game_asset_imports as native_fixture
from scriptneko.adapters.game_library import GameLibrary
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.packages import profile_files
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.game_library.paths import open_readonly as safe_open
from scriptneko.services.projects import ProjectError


class LibraryStreamTests(TestCase):
    def test_authority_loss_is_a_revoked_event_not_an_uncaught_stream_error(self):
        for kind in (GameAssetError, ProjectError):
            def denied(*args):
                raise kind('forbidden', 'Authority was revoked')
            owner = SimpleNamespace(runtime=SimpleNamespace(closing=Event()), status=denied)
            events = list(GameLibrary.events(owner, 1, uuid4().hex))
            self.assertEqual(events, ['event: revoked\ndata: {"code": "forbidden"}\n\n'])

    def test_active_stream_wakes_on_revision_change_and_also_handles_change_before_wait(self):
        for before_wait in (True, False):
            changed, closing, entered = Condition(), Event(), Event()
            identity = uuid4().hex
            snapshot = {'state': 'detecting', 'revision': 1}
            owner = SimpleNamespace(runtime=SimpleNamespace(closing=closing), changed=changed,
                                    detections={identity: {'snapshot': snapshot}},
                                    status=lambda *args: dict(snapshot))
            stream = GameLibrary.events(owner, 1, identity)
            self.assertIn('"revision": 1', next(stream))
            if before_wait:
                with changed:
                    snapshot.update(state='ready', revision=2)
                    changed.notify_all()
                self.assertIn('"revision": 2', next(stream))
                self.assertEqual(list(stream), [])
                continue
            result = []
            wait = changed.wait

            def observed_wait(*args, **kwargs):
                entered.set()
                return wait(*args, **kwargs)

            changed.wait = observed_wait
            thread = Thread(target=lambda: result.extend(stream), daemon=True)
            thread.start()
            try:
                self.assertTrue(entered.wait(2))
                with changed:
                    snapshot.update(state='ready', revision=2)
                    changed.notify_all()
                thread.join(2)
                self.assertFalse(thread.is_alive())
                self.assertTrue(any('"revision": 2' in event for event in result), result)
            finally:
                closing.set()
                with changed:
                    changed.notify_all()
                thread.join(2)


class LocalLibraryTests(host.AppTestCase):
    def setUp(self):
        native_fixture.NativeImportTests.setUp(self)
        self.library = self.runtime.game_library
        self.game_root = self.runtime.paths.root / 'local-game-fixture'
        self.game_root.mkdir()
        for name, raw in self.inputs.items():
            (self.game_root / name).write_bytes(raw)
        self.installation = SimpleNamespace(store='epic', store_id='fixture-game', name='Fixture installation',
                                            root=self.game_root, manifest_evidence={})
        self.library.discover = lambda: SimpleNamespace(installations=(self.installation,), diagnostics=())

    def check_schema(self, name, value, document='game-library'):
        from jsonschema import Draft202012Validator
        from referencing import Registry
        from referencing.jsonschema import DRAFT202012
        source = Path(__file__).resolve().parents[1] / ('schemas/' + document + '.openapi.json')
        contract = json.loads(source.read_text(encoding='utf-8'))
        assets = source.with_name('game-assets.openapi.json')
        registry = Registry().with_resource(assets.name, DRAFT202012.create_resource(
            json.loads(assets.read_text(encoding='utf-8'))))
        Draft202012Validator({'$ref': '#/components/schemas/' + name,
                              'components': contract['components']}, registry=registry).validate(value)

    def detect(self):
        scan = self.client.post('/api/v1/local-game-library/scan', json={})
        self.assertEqual(scan.status_code, 200, scan.json)
        self.check_schema('Scan', scan.json)
        self.installation_id = scan.json['items'][0]['installation_id']
        response = self.client.post('/api/v1/local-game-library/detections', json={'installation_id': self.installation_id})
        self.assertEqual(response.status_code, 202, response.json)
        self.check_schema('Detection', response.json)
        self.detection_id = response.json['detection_id']
        deadline = monotonic() + 30
        while monotonic() < deadline:
            value = self.library.status(1, self.detection_id)
            if value['state'] in ('ready', 'failed', 'cancelled'):
                self.check_schema('Detection', value)
                return value
            sleep(.01)
        self.fail('Local fixture detection timed out: ' + repr(value))

    def test_scan_recipe_hint_is_not_a_fingerprint_or_selection_and_reads_no_payload(self):
        with patch('scriptneko.game_library.paths.open_readonly', side_effect=AssertionError('Payload read during scan')):
            response = self.client.post('/api/v1/local-game-library/scan', json={})
        self.assertEqual(response.status_code, 200, response.json)
        self.check_schema('Scan', response.json)
        self.assertEqual(response.json['items'][0]['recipe_hint'], 'candidate')
        self.assertEqual(self.library.selections, {})
        self.assertEqual(self.library.detections, {})
        (self.game_root / 'scene.int').write_bytes(b'wrong edition')
        again = self.client.post('/api/v1/local-game-library/scan', json={})
        self.assertEqual(again.json['items'][0]['recipe_hint'], 'candidate')
        self.assertNotIn(str(self.game_root), json.dumps(again.json))

    def plan(self, detection=None):
        detection = detection or self.detect()
        self.assertEqual(detection['state'], 'ready', detection)
        candidate = next(item for item in detection['candidates'] if item['profile_id'] == self.profile.profile_id)
        return {key: self.values[key] for key in ('operation_id', 'name', 'folder', 'source_locale', 'target_locale')} | {
            'selection_id': candidate['selection_id'], 'import_kinds': ['dialogue', 'image']}

    def ready(self):
        return native_fixture.NativeImportTests.ready(self)

    def detect_bundle(self, profiles=None):
        profiles = profiles or [self.profile]
        anchors = [{'anchor': 'scene.int', 'profile_id': item.profile_id, 'version': item.version}
                   for item in profiles]
        with patch.object(self.runtime.game_assets, 'list_profiles', return_value=()), \
                patch('scriptneko.adapters.folder_discovery.anchors', return_value={'items': anchors}), \
                patch('scriptneko.adapters.folder_discovery.bundled_profiles', return_value=profiles) as bundles, \
                patch('scriptneko.adapters.folder_discovery.activate') as enable:
            detection = self.detect()
            enable.assert_not_called()
            bundles.assert_called_once()
            self.assertEqual(bundles.call_args.args[1], [item.profile_id for item in profiles])
            return detection

    def test_only_confirmed_bundled_selection_enables_the_exact_profile_for_all_stores(self):
        path = '/api/v1/local-game-library/activate'
        for store in ('steam', 'gog', 'epic'):
            with self.subTest(store=store), patch('scriptneko.adapters.folder_discovery.activate') as activate:
                self.installation.store = store
                self.installation.store_id = '1418180' if store == 'steam' else 'unknown'
                detection = self.detect_bundle()
                self.assertEqual(detection['status'], 'confirmed', detection)
                self.assertTrue(detection['candidates'][0]['auto_enable'])
                selection = {'selection_id': detection['candidates'][0]['selection_id']}
                self.check_schema('Activation', selection)
                self.assertEqual(self.client.post(path, json=selection | {'profile_id': 'other:fake'}).status_code, 400)
                self.assertEqual(self.client.post(path, json=selection, headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
                self.assertEqual(self.client.post(path, json=selection, headers={'Forwarded':'for=192.0.2.1'}).status_code, 403)
                activate.assert_not_called()
                response = self.client.post(path, json=selection)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json, {'success': True, **selection})
                self.check_schema('Activated', response.json)
                activate.assert_called_once()
                runtime, identity, recipe = activate.call_args.args
                self.assertIs(runtime, self.runtime)
                self.assertEqual(identity[0], 1)
                self.assertEqual(recipe, {'profile_id': self.profile.profile_id, 'profile_version': self.profile.version})
        # A confirmed selection still goes through the ordinary native importer.
        response = self.client.post('/api/v1/local-game-library/imports', json=self.plan(detection))
        self.assertIn(response.status_code, (200, 202), response.json)
        self.assertEqual(self.ready()['state'], 'ready')

    def test_cancelled_changed_mismatched_and_already_active_selections_do_not_enable_plugins(self):
        path = '/api/v1/local-game-library/activate'
        with patch('scriptneko.adapters.folder_discovery.activate') as activate:
            active = self.plan()
            self.assertEqual(self.client.post(path, json={'selection_id': active['selection_id']}).status_code, 400)
            cancelled = self.detect_bundle()
            self.library.cancel(1, cancelled['detection_id'])
            selection = {'selection_id': cancelled['candidates'][0]['selection_id']}
            self.assertEqual(self.client.post(path, json=selection).status_code, 404)
            stale = self.detect_bundle()
            (self.game_root / 'scene.int').write_bytes(b'another edition')
            selection = {'selection_id': stale['candidates'][0]['selection_id']}
            response = self.client.post(path, json=selection)
            self.assertEqual((response.status_code, response.json['code']), (409, 'source_changed'))
            mismatch = self.detect_bundle()
            self.assertEqual(mismatch['status'], 'no_match')
            self.assertNotIn('selection_id', mismatch['candidates'][0])
            self.assertNotIn('auto_enable', mismatch['candidates'][0])
            activate.assert_not_called()

    def test_ambiguous_bundle_activates_only_the_explicitly_chosen_edition(self):
        second = replace(self.profile, profile_id='fixture:second')
        value = self.detect_bundle([self.profile, second])
        self.assertEqual(value['status'], 'ambiguous', value)
        selected = next(row for row in value['candidates'] if row['profile_id'] == second.profile_id)
        with patch('scriptneko.adapters.folder_discovery.activate') as activate:
            result = self.client.post('/api/v1/local-game-library/activate', json={'selection_id': selected['selection_id']})
            self.assertEqual(result.status_code, 200, result.json)
            activate.assert_called_once()
            self.assertEqual(activate.call_args.args[-1]['profile_id'], second.profile_id)

    def test_confirmed_nested_folder_reads_only_recipe_sources_and_creates_one_native_project(self):
        nested = self.game_root / 'gameData'
        nested.mkdir()
        for name in self.inputs:
            (self.game_root / name).rename(nested / name)
        (self.game_root / 'unrelated.exe').write_bytes(b'Never read this file')
        opened = []

        def observe(root, relative):
            opened.append(relative)
            self.assertNotIn('.exe', relative)
            return safe_open(root, relative)

        with patch('scriptneko.game_library.paths.open_readonly', side_effect=observe):
            detection = self.detect()
        self.assertEqual((detection['status'], detection['matched']), ('confirmed', True), detection)
        self.assertEqual(set(opened), {'gameData/scene.int', 'gameData/image.int'})
        self.assertNotIn(str(self.game_root), json.dumps(detection))
        plan = self.plan(detection)
        response = self.client.post('/api/v1/local-game-library/imports', json=plan)
        self.assertIn(response.status_code, (200, 202), response.json)
        self.assertEqual(response.json['source_transport'], 'library')
        self.assertFalse(response.json['requires_upload'])
        self.check_schema('Operation', response.json, 'game-assets')
        first = self.ready()
        self.check_schema('Operation', first, 'game-assets')
        self.assertEqual((first['inspection']['dialogue'], first['inspection']['image']), (1, 1))
        self.assertNotIn(str(self.game_root), json.dumps(first))
        self.library.selections.clear()  # Lost ACK survives expired in-memory selection.
        replay = self.client.post('/api/v1/local-game-library/imports', json=plan)
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['project']['id'], first['project']['id'])
        export_id = uuid4().hex
        self.runtime.game_asset_exports.prepare(1, first['project']['id'], export_id, include_images=True)
        deadline = monotonic() + 10
        while monotonic() < deadline:
            delivery = self.service.status(1, export_id)
            if delivery['state'] in ('ready', 'failed'):
                break
            sleep(.01)
        self.assertEqual(delivery['state'], 'ready', delivery)
        for name, raw in self.inputs.items():
            path, _ = self.runtime.game_asset_exports.file(1, first['project']['id'], export_id, name)
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual((nested / name).read_bytes(), raw)

    def test_unknown_incomplete_and_wrong_sha_do_not_get_an_import_capability(self):
        (self.game_root / 'scene.int').unlink()
        missing = self.detect()
        self.assertEqual((missing['status'], missing['candidates']), ('no_match', []))
        (self.game_root / 'scene.int').write_bytes(b'wrong bytes')
        wrong = self.detect()
        candidate = next(item for item in wrong['candidates'] if item['profile_id'] == self.profile.profile_id)
        self.assertFalse(candidate['confirmed'])
        self.assertNotIn('selection_id', candidate)
        self.assertEqual(wrong['status'], 'no_match')

    def test_unverified_and_ambiguous_profiles_require_explicit_candidate_selection(self):
        unverified = replace(self.profile, profile_id='fixture:unverified', sources=tuple(replace(item, sha256=None) for item in self.profile.sources))
        self.runtime.game_assets.register_game_profile(unverified)
        second = replace(self.profile, profile_id='fixture:second')
        self.runtime.game_assets.register_game_profile(second)
        value = self.detect()
        self.assertEqual(value['status'], 'ambiguous')
        candidates = {item['profile_id']: item for item in value['candidates']}
        self.assertTrue(candidates[self.profile.profile_id]['confirmed'])
        self.assertTrue(candidates[second.profile_id]['confirmed'])
        self.assertFalse(candidates[unverified.profile_id]['confirmed'])
        self.assertIn('selection_id', candidates[unverified.profile_id])
        self.assertFalse(value['matched'])

    def test_explicit_selection_from_two_confirmed_profiles_imports_that_profile(self):
        second = replace(self.profile, profile_id='fixture:second')
        self.runtime.game_assets.register_game_profile(second)
        detection = self.detect()
        self.assertEqual((detection['status'], detection['matched']), ('ambiguous', False))
        candidates = {item['profile_id']: item for item in detection['candidates']}
        self.assertTrue(candidates[second.profile_id]['confirmed'])
        plan = {key: self.values[key] for key in ('operation_id', 'name', 'folder', 'source_locale', 'target_locale')}
        plan.update(selection_id=candidates[second.profile_id]['selection_id'], import_kinds=['dialogue', 'image'])
        response = self.client.post('/api/v1/local-game-library/imports', json=plan)
        self.assertIn(response.status_code, (200, 202), response.json)
        result = self.ready()
        self.assertEqual((result['inspection']['dialogue'], result['inspection']['image']), (1, 1))
        self.assertEqual(self.service._load(self.operation)['profile']['profile_id'], second.profile_id)

    def test_metadata_matching_preflights_each_complete_profile_once_and_ignores_unrelated_codecs(self):
        unrelated = replace(self.profile, profile_id='fixture:unrelated', sources=(
            replace(self.profile.sources[0], name='not-installed.arc'),))
        self.runtime.game_assets.register_game_profile(unrelated)
        backup = self.game_root / 'second-complete-root'
        backup.mkdir()
        for name, raw in self.inputs.items():
            (backup / name).write_bytes(raw)
        with (patch('scriptneko.adapters.game_library.profile_capabilities', wraps=profile_capabilities) as preflight,
              patch('scriptneko.adapters.game_library.profile_files', wraps=profile_files) as materialized):
            detection = self.detect()
        self.assertEqual(detection['status'], 'ambiguous', detection)
        called = [call.args[0].profile_id for call in preflight.call_args_list]
        self.assertNotIn(unrelated.profile_id, called)
        self.assertEqual(called.count(self.profile.profile_id), 1)
        self.assertEqual(len(called), len(set(called)), called)
        self.assertEqual(sum(item['profile_id'] == self.profile.profile_id for item in detection['candidates']), 2)
        flattened = [call.args[0].profile_id for call in materialized.call_args_list]
        self.assertEqual(len(flattened), len(set(flattened)), flattened)

    def test_source_change_after_selection_is_rejected_before_any_native_job_is_created(self):
        plan = self.plan()
        with patch.object(self.runtime.game_assets, 'get_profile', side_effect=GameAssetError('plugin_unavailable', 'Unavailable')):
            missing = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(missing.status_code, 409, missing.json)
            self.assertFalse(self.service._directory(self.operation).exists())
        with patch.object(self.runtime.game_assets, 'get_profile', return_value=replace(self.profile, description='Changed profile')):
            changed = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual((changed.status_code, changed.json['code']), (409, 'profile_changed'))
            self.assertFalse(self.service._directory(self.operation).exists())
        (self.game_root / 'scene.int').write_bytes(b'changed')
        response = self.client.post('/api/v1/local-game-library/imports', json=plan)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(response.json['code'], 'source_changed')
        self.assertFalse(self.service._directory(self.operation).exists())

    def test_copy_rechecks_exact_bytes_even_with_restored_metadata_and_never_publishes(self):
        plan = self.plan()
        original = (self.game_root / 'scene.int').read_bytes()
        import os
        target = self.game_root / 'scene.int'
        previous = target.stat()
        target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        os.utime(target, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        response = self.client.post('/api/v1/local-game-library/imports', json=plan)
        self.assertIn(response.status_code, (202, 409), response.json)
        if response.status_code == 202:
            deadline = monotonic() + 10
            while monotonic() < deadline:
                job = self.service.status(1, self.operation)
                if job['state'] == 'failed':
                    break
                sleep(.01)
            self.assertEqual(job['state'], 'failed', job)
            self.assertEqual(job['error']['code'], 'source_changed')
            self.assertIsNone(job['project'])
            revision = job['revision']
            replayed = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(replayed.json['state'], 'failed', replayed.json)
            unchanged = self.service.status(1, self.operation)
            self.assertEqual((unchanged['state'], unchanged['revision']), ('failed', revision))

    def test_cancel_invalidates_candidate_token_and_sse_is_a_full_snapshot(self):
        plan = self.plan()
        stream = self.client.get('/api/v1/local-game-library/detections/' + self.detection_id + '/events')
        self.assertEqual(stream.status_code, 200)
        data = stream.data.decode()
        self.assertIn('event: progress', data)
        self.assertIn('"installation_id":', data)
        response = self.client.delete('/api/v1/local-game-library/detections/' + self.detection_id, json={})
        self.assertEqual(response.json['state'], 'cancelled')
        rejected = self.client.post('/api/v1/local-game-library/imports', json=plan)
        self.assertEqual(rejected.status_code, 404, rejected.json)

    def test_boundary_admin_csrf_remote_forwarding_and_arbitrary_paths(self):
        local = self.client.get('/api/v1/local-game-library/capabilities')
        self.assertTrue(local.json['available'])
        self.check_schema('Capabilities', local.json)
        remote = self.client.get('/api/v1/local-game-library/capabilities', base_url='https://example.test',
                                 environ_overrides={'REMOTE_ADDR': '192.0.2.1'})
        # A different origin has no local session cookie; it cannot enumerate metadata.
        self.assertIn(remote.status_code, (401, 403))
        forwarded = self.client.get('/api/v1/local-game-library/capabilities', base_url='https://localhost',
                                    headers={'X-Forwarded-For': '192.0.2.1'})
        self.assertEqual(forwarded.json, {'success': True, 'available': False, 'stores': []})
        with patch.object(self.library, 'scan', side_effect=AssertionError('Remote metadata access')):
            blocked = self.client.post('/api/v1/local-game-library/scan', json={}, headers={'Forwarded': 'for=192.0.2.1'})
            self.assertEqual(blocked.status_code, 403)
        csrf = self.client.post('/api/v1/local-game-library/scan', json={}, headers={'X-CSRF-Token': 'wrong'})
        self.assertEqual(csrf.status_code, 403)
        invalid = self.client.post('/api/v1/local-game-library/detections', json={'installation_id': uuid4().hex, 'root': str(self.game_root)})
        self.assertEqual(invalid.status_code, 400)
        anonymous = self.runtime.app.test_client().get('/api/v1/local-game-library/capabilities')
        self.assertEqual(anonymous.status_code, 401)
        member = self.runtime.app.test_client()
        with member.session_transaction() as session:
            session.update(host.seed_session(host.credential_user(2)))
        self.assertEqual(member.get('/api/v1/local-game-library/capabilities').status_code, 403)

    def test_opaque_tokens_are_actor_bound_and_cancel_during_metadata_enumeration_is_terminal(self):
        entered, release = Event(), Event()

        def paused(root, *, check):
            entered.set()
            release.wait(10)
            check()
            return ('scene.int', 'image.int')

        installation = self.library.scan(1)['items'][0]['installation_id']
        with patch('scriptneko.game_library.inventory.list_relative_files', side_effect=paused):
            initial = self.library.detect(1, installation)
            self.assertTrue(entered.wait(5))
            other_id = host.data().user('other-local-admin', 'fixture-password', 'admin')
            for method, args in ((self.library.detect, (installation,)),
                                 (self.library.status, (initial['detection_id'],))):
                with self.assertRaises(GameAssetError) as denied:
                    method(other_id, *args)
                self.assertEqual(denied.exception.code, 'not_found')
            cancelled = self.library.cancel(1, initial['detection_id'])
            release.set()
        self.assertEqual(cancelled['state'], 'cancelled')
        sleep(.02)
        self.assertEqual(self.library.status(1, initial['detection_id'])['state'], 'cancelled')
        self.assertEqual(self.library.selections, {})

    def test_public_upload_transport_cannot_reinterpret_or_write_local_job(self):
        plan = self.plan()
        entered, release = Event(), Event()
        original = self.library._copy

        def paused(identity):
            entered.set()
            release.wait(10)
            return original(identity)

        with patch.object(self.library, '_copy', side_effect=paused):
            response = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(response.status_code, 202, response.json)
            self.assertTrue(entered.wait(5))
            try:
                raw = self.inputs['scene.int']
                part = self.client.put('/api/v1/game-assets/imports/' + self.operation + '/sources/scene.int/parts/0',
                                       data=raw, content_type='application/octet-stream', headers={'X-Part-SHA256': sha256(raw).hexdigest()})
                self.assertEqual(part.status_code, 409, part.json)
                seal = self.client.post('/api/v1/game-assets/imports/' + self.operation + '/seal', json={})
                self.assertEqual(seal.status_code, 409, seal.json)
                begin = self.client.post('/api/v1/game-assets/imports', json=self.values | {
                    'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]})
                self.assertEqual(begin.status_code, 409, begin.json)
                self.assertFalse(self.service.status(1, self.operation)['requires_upload'])
            finally:
                release.set()
        self.ready()

    def test_receiving_local_job_recovers_lazily_without_live_selection_tokens(self):
        plan = self.plan()
        with patch.object(self.library, 'recover'):
            response = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(response.status_code, 202)
        # Simulate a fresh adapter after process restart; durable evidence lives
        # in the same canonical job, not in transient discovery tokens.
        replacement = GameLibrary(self.runtime)
        self.runtime.game_library = replacement
        first = self.ready()
        self.assertEqual(first['state'], 'ready')
        self.assertEqual(first['source_transport'], 'library')
        stored = self.service._load(self.operation)
        self.assertEqual({item['name']: item['sha256'] for item in stored['local_source']['files']},
                         {name: sha256(raw).hexdigest() for name, raw in self.inputs.items()})

    def test_two_accepted_jobs_run_without_status_reads_and_full_queue_rejects_before_allocation(self):
        plan = self.plan()
        second_id = uuid4().hex
        second = plan | {'operation_id': second_id, 'folder': 'Second-' + second_id[:12], 'name': 'Second local game'}
        entered, release = Event(), Event()
        original = self.library._copy

        def paused(identity):
            entered.set()
            release.wait(10)
            return original(identity)

        with patch.object(self.library, '_copy', side_effect=paused):
            first = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(first.status_code, 202, first.json)
            self.assertTrue(entered.wait(5))
            try:
                accepted = self.client.post('/api/v1/local-game-library/imports', json=second)
                self.assertEqual(accepted.status_code, 202, accepted.json)
                self.assertEqual(self.library.copying, {self.operation, second_id})
            finally:
                release.set()
        deadline = monotonic() + 15
        while monotonic() < deadline:
            # Read disk evidence, never a status/recovery method or SSE. Both
            # accepted producers must already have been independently queued.
            records = [self.service._load(identity) for identity in (self.operation, second_id)]
            if all(record['state'] in ('ready', 'failed') for record in records):
                break
            sleep(.02)
        self.assertEqual([record['state'] for record in records], ['ready', 'ready'], records)
        third_id = uuid4().hex
        third = plan | {'operation_id': third_id, 'folder': 'Rejected-' + third_id[:12]}
        with self.library.lock:
            self.assertFalse(self.library.copying)
            self.library.copying.update(uuid4().hex for _ in range(4))
        try:
            rejected = self.client.post('/api/v1/local-game-library/imports', json=third)
            self.assertEqual(rejected.status_code, 429, rejected.json)
            self.assertFalse(self.service._directory(third_id).exists())
        finally:
            with self.library.lock:
                self.library.copying.clear()

    def test_transient_copy_failure_retries_only_explicitly_through_canonical_begin_and_keeps_parts(self):
        plan = self.plan()
        part = self.service.uploads.part

        def no_space(actor, identity, name, position, data, digest, **options):
            if name == 'image.int':
                raise GameAssetError('disk_space', 'Synthetic staging has no free space')
            return part(actor, identity, name, position, data, digest, **options)

        with patch.object(self.service.uploads, 'part', side_effect=no_space) as attempts:
            response = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(response.status_code, 202, response.json)
            deadline = monotonic() + 10
            while monotonic() < deadline:
                failed = self.service._load(self.operation)
                if failed['state'] == 'failed':
                    break
                sleep(.01)
            self.assertEqual((failed['state'], failed['error']['code']), ('failed', 'disk_space'))
            saved = next(source for source in failed['upload']['sources'] if source['name'] == 'scene.int')['parts']
            self.assertEqual(len(saved), 1)
            count = attempts.call_count
            for _ in range(2):
                current = self.service.status(1, self.operation)
                self.assertEqual(current['state'], 'failed')
                self.assertFalse(current['requires_upload'])
            events = ''.join(self.service.events(1, self.operation))
            self.assertIn('"state": "failed"', events)
            self.assertEqual(attempts.call_count, count)
        self.library.selections.clear()
        deadline = monotonic() + 5
        while self.library.is_copying(self.operation) and monotonic() < deadline:
            sleep(.01)
        with self.library.lock:
            self.assertFalse(self.library.copying)
            self.library.copying.update(uuid4().hex for _ in range(4))
        try:
            rejected = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(rejected.status_code, 429, rejected.json)
            self.assertEqual(self.service._load(self.operation)['state'], 'failed')
        finally:
            with self.library.lock:
                self.library.copying.clear()
        with patch.object(self.service.uploads, 'begin', wraps=self.service.uploads.begin) as begin:
            retried = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(retried.status_code, 202, retried.json)
            begin.assert_called_once()
        result = self.ready()
        self.assertEqual(result['state'], 'ready')
        stored = self.service._load(self.operation)
        self.assertEqual(next(source for source in stored['upload']['sources'] if source['name'] == 'scene.int')['parts'], saved)
        with self.runtime.project_work() as work:
            count = work.connection.execute("SELECT count(*) FROM projects WHERE json_extract(metadata,'$._game_assets_import')=?", (self.operation,)).fetchone()[0]
        self.assertEqual(count, 1)

    def test_explicit_retry_during_failed_producer_cleanup_runs_without_a_further_status_read(self):
        plan = self.plan()
        part, fail = self.service.uploads.part, self.service._failed
        failed_saved, release = Event(), Event()
        triggered = False

        def transient_once(actor, identity, name, position, data, digest, **options):
            nonlocal triggered
            if not triggered:
                triggered = True
                raise GameAssetError('disk_space', 'Synthetic transient copy failure')
            return part(actor, identity, name, position, data, digest, **options)

        def pause_cleanup(job, error, **options):
            if not isinstance(error, GameAssetError):
                import traceback
                traceback.print_exception(error)
            fail(job, error, **options)
            failed_saved.set()
            release.wait(10)

        with (patch.object(self.service.uploads, 'part', side_effect=transient_once),
              patch.object(self.service, '_failed', side_effect=pause_cleanup)):
            first = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(first.status_code, 202, first.json)
            self.assertTrue(failed_saved.wait(5))
            try:
                self.assertIn(self.operation, self.library.copying)
                retried = self.client.post('/api/v1/local-game-library/imports', json=plan)
                self.assertEqual(retried.status_code, 202, retried.json)
                self.assertEqual(retried.json['state'], 'receiving')
            finally:
                release.set()
            deadline = monotonic() + 15
            while monotonic() < deadline:
                stored = self.service._load(self.operation)
                if stored['state'] in ('ready', 'failed'):
                    break
                sleep(.01)
            self.assertEqual(stored['state'], 'ready', stored)

    def test_prepare_failure_resumes_verified_private_snapshot_without_reopening_changed_installation(self):
        plan = self.plan()
        with patch.object(self.service, '_prepare', side_effect=GameAssetError('disk_space', 'Synthetic prepare failure')):
            started = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(started.status_code, 202, started.json)
            deadline = monotonic() + 10
            while monotonic() < deadline:
                failed = self.service._load(self.operation)
                if failed['state'] == 'failed':
                    break
                sleep(.01)
        self.assertEqual(failed['error']['code'], 'disk_space', failed)
        self.assertIsNone(failed['project'])
        self.assertTrue(failed['upload']['sealed'])
        expected = {name: {'size': len(raw), 'sha256': sha256(raw).hexdigest()} for name, raw in self.inputs.items()}
        self.assertEqual(failed['input_fingerprints'], expected)
        tampered = json.loads(json.dumps(failed))
        tampered['input_fingerprints']['scene.int']['sha256'] = '0' * 64
        with self.assertRaises(GameAssetError) as rejected:
            GameLibrary.validate_source(tampered)
        self.assertEqual(rejected.exception.code, 'lineage')
        for name in self.inputs:
            (self.game_root / name).write_bytes(b'New installed game version; not part of accepted snapshot')
        with patch('scriptneko.game_library.paths.open_readonly', side_effect=AssertionError('Accepted private snapshot must not reopen live game files')):
            retried = self.client.post('/api/v1/local-game-library/imports', json=plan)
            self.assertEqual(retried.status_code, 202, retried.json)
            ready = self.ready()
        self.assertEqual(ready['state'], 'ready')
        stored = self.service._load(self.operation)
        self.assertEqual(stored['input_fingerprints'], expected)
        for name, raw in self.inputs.items():
            self.assertEqual((self.service._directory(self.operation) / 'inputs' / name).read_bytes(), raw)

