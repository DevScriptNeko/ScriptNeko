"""Dashboard isolation and filesystem projection through the current API."""
from fixture_data import fixture_project_id, fixture_source, seed_job

from fixture_data import FixtureData

import json
import sqlite3
from unittest.mock import patch
from pathlib import Path
from jsonschema import Draft202012Validator
import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project_id = fixture.project_id()
        self.url = "/api/v1/dashboard"
        self.folder = self.runtime.paths.projects / "Fixture"
        (self.folder / "a.json").write_text(
            json.dumps(
                {
                    "entries": [
                        {"id": "one", "text": "Hello"},
                        {"id": "two", "text": "World"},
                    ]
                }
            )
        )

    def test_draft_import_correlates_only_valid_opaque_operation_identities(self):
        operation = 'a' * 32
        receipt = {'version': 2, 'upload_id': operation, 'sha256': 'b' * 64,
                   'name': 'Private source name', 'actor_id': 1, 'import_kinds': ['dialogue'],
                   'graphics_count': 0, 'dialogue_count': 1, 'source_locale': 'en', 'target_locale': 'pl'}
        legacy = {key: receipt[key] for key in ('upload_id', 'sha256', 'name', 'actor_id')}
        native = {'kind': 'native', 'operation_id': operation}
        sources = {'kind': 'sources', 'operation_id': operation}
        cases = [
            ({}, None),
            ({'_game_assets_import': operation}, native),
            ({'_archive_import': receipt}, sources),
            ({'_archive_import': legacy}, sources),
            ({'_archive_import': receipt | {'actor_id': 2}}, None),
            ({'_archive_import': receipt | {'actor_id': True}}, None),
            ({'_archive_import': receipt | {'upload_id': 'invalid'}}, None),
            ({'_archive_import': receipt | {'sha256': 'invalid'}}, None),
            ({'_archive_import': receipt | {'secret': 'PRIVATE credential'}}, None),
            ({'_game_assets_import': operation, '_archive_import': receipt}, native),
            ({'_game_assets_import': operation, 'status': 'active'}, None),
            ({'_archive_import': receipt, 'status': 'paused'}, None),
        ]
        cases.extend(({'_game_assets_import': value}, None)
                     for value in (None, True, {}, '', 'A' * 32, operation + '\n', '../' + operation))
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/dashboard.openapi.json').read_text(encoding='utf-8'))
        validator = Draft202012Validator({'$ref': '#/components/schemas/Dashboard', 'components': document['components']})
        for values, expected in cases:
            with self.subTest(values=values):
                FixtureData(self.runtime.paths.database).patch_project_metadata(
                    'Fixture', {'status': 'draft', **values},
                    remove=tuple(key for key in ('_game_assets_import', '_archive_import') if key not in values))
                response = self.admin.get(self.url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json['projects'][self.project_id]['draft_import'], expected)
                validator.validate(response.json)
                serialized = json.dumps(response.json)
                for private in ('_game_assets_import', '_archive_import', 'sha256', 'Private source name', 'PRIVATE credential', 'b' * 64):
                    self.assertNotIn(private, serialized)
                # The hint belongs only to the dashboard DTO, not Project.public().
                self.assertNotIn('draft_import', self.runtime.projects.get(1, self.project_id))

    def test_draft_import_preserves_project_visibility_and_source_receipt_ownership(self):
        operation = 'c' * 32
        receipt = {'upload_id': operation, 'sha256': 'd' * 64, 'name': 'Private source name', 'actor_id': 1}
        data = FixtureData(self.runtime.paths.database)
        data.patch_project_metadata('Fixture', {'status': 'draft', '_archive_import': receipt})
        self.assertEqual(self.member.get(self.url).json['projects'], {})
        self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2))
        self.assertEqual(self.admin.get(self.url).json['projects'][self.project_id]['draft_import'],
                         {'kind': 'sources', 'operation_id': operation})
        self.assertIsNone(self.member.get(self.url).json['projects'][self.project_id]['draft_import'])
        data.patch_project_metadata('Fixture', {'_game_assets_import': operation}, remove=('_archive_import',))
        self.assertEqual(self.member.get(self.url).json['projects'][self.project_id]['draft_import'],
                         {'kind': 'native', 'operation_id': operation})
        self.admin.delete(fixture.project_member_url(self.admin, 'Fixture', 2))
        self.assertEqual(self.member.get(self.url).json['projects'], {})

    def test_file_growth_does_not_add_database_connections_or_selects(self):
        from collections import Counter
        from scriptneko.adapters.persistence import sqlite
        connect = sqlite.connect
        measurements = []
        for count in (10, 60):
            for index in range(count):
                (self.folder / f'scale{index:03}.json').write_text(
                    '{"entries":[{"id":"one","text":"Synthetic scale input"}]}', encoding='utf-8')
            queries = Counter()
            connections = []
            def traced(path):
                conn = connect(path)
                connections.append(conn)
                conn.set_trace_callback(lambda sql: queries.update([sql.split()[0].upper()]))
                return conn
            with patch.object(sqlite, 'connect', traced):
                response = self.admin.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json['projects'][self.project_id]['files']), count + 1)
            measurements.append((len(connections), queries['SELECT']))
        self.assertEqual(measurements[0], measurements[1])
        self.assertLessEqual(measurements[1][0], 4)
        self.assertLessEqual(measurements[1][1], 12)

    def test_dashboard_reads_only_visible_live_document_jobs_not_detached_history(self):
        from scriptneko.adapters.persistence import jobs
        visible = self.runtime.jobs.create_file(self.project_id, 'a.json', {}, 'fixture', 1)
        hidden = self.runtime.projects.create(1, {'folder': 'Hidden', 'name': 'Hidden', 'templates': ['fixture']})
        (self.runtime.paths.projects / 'Hidden/a.json').write_text('{"entries":[{"id":"one","text":"Hidden"}]}')
        self.runtime.jobs.create_file(hidden['id'], 'a.json', {}, 'fixture', 1)
        self.runtime.projects.assign(1, self.project_id, 2, roles=['editor'])
        with self.runtime.edit_work(write=True) as work:
            for index in range(60):
                seed_job(work.connection, '''INSERT INTO translation_jobs
                    (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                    VALUES (?,'Fixture',?,?,1,'fixture','hash','{}','cancelled',1,1)''',
                    (f'archive-{index}', f'archive-{index}.json', self.project_id))
            # Actual deletion detaches terminal history through the V30 foreign
            # key. No source files/entries are created for these archive fixtures.
            work.connection.execute("DELETE FROM documents WHERE file_key LIKE 'archive-%'")
            work.commit()
        with patch.object(jobs, 'summarize', wraps=jobs.summarize) as projection:
            response = self.member.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json['projects']), {self.project_id})
        self.assertEqual(response.json['projects'][self.project_id]['files']['a.json']['job']['id'], visible['id'])
        self.assertEqual(projection.call_count, 1, 'Dashboard materialized invisible or detached jobs')
        # Administrative paged history stays available; optimization must not
        # erase it, compact it or attach it to the current document.
        archive = self.admin.get('/api/v1/jobs/archive-0').json
        self.assertIsNone(archive['document_id'])
        self.assertEqual(archive['state'], 'cancelled')
        self.assertEqual(self.admin.get('/api/v1/jobs').json['total'], 62)

    def historical_file(self, key, *, folder='Fixture'):
        from scriptneko.adapters.persistence.queue_baselines import BaselinesRepository
        from scriptneko.adapters.queue_baselines import recipe_digest, text_digest
        from scriptneko.adapters.translation_jobs import source_digest
        from scriptneko.services.edits import Actor
        path = self.runtime.paths.projects / folder / key
        path.write_text('{"entries":[{"id":"one","text":"Hello"},{"id":"two","text":"World"}]}')
        project_id, document_id = FixtureData(self.runtime.paths.database).document(folder, key)
        self.runtime.editing.import_units(Actor(1), project_id, document_id, [
            {'unit_id': 'one', 'source_text': 'Hello', 'target_text': ''},
            {'unit_id': 'two', 'source_text': 'World', 'order': 1}])
        with self.runtime.edit_work(write=True) as work:
            BaselinesRepository(work.connection).save(project_id, key, {
                'source_hash': source_digest(path), 'recipe_hash': recipe_digest(self.runtime.templates.get_template('fixture').recipe),
                'total': 2, 'completed': {'one': text_digest('Hello')}, 'issues': []})
            work.commit()
        return project_id, document_id

    def test_historical_growth_does_not_add_connections_or_selects(self):
        from collections import Counter
        from scriptneko.adapters.persistence import sqlite
        connect = sqlite.connect
        measurements = []
        previous = 0
        for count in (10, 60):
            for index in range(previous, count):
                self.historical_file(f'history{index:03}.json')
            previous = count
            queries, connections = Counter(), []
            def traced(path):
                conn = connect(path)
                connections.append(conn)
                conn.set_trace_callback(lambda sql: queries.update([sql.split()[0].upper()]))
                return conn
            with patch.object(sqlite, 'connect', traced):
                response = self.admin.get(self.url)
            self.assertEqual(response.status_code, 200)
            files = response.json['projects'][self.project_id]['files']
            self.assertEqual(len(files), count + 1)
            self.assertTrue(all(f['status'] == 'pending' and f['progress'] == 50
                                for key, f in files.items() if key.startswith('history')))
            measurements.append((len(connections), queries['SELECT']))
        self.assertEqual(measurements[0], measurements[1])
        self.assertLessEqual(measurements[1][0], 3)
        self.assertLessEqual(measurements[1][1], 12)

    def test_historical_snapshot_is_authorized_and_cannot_mix_concurrent_edits(self):
        self.historical_file('a.json')
        hidden = self.runtime.projects.create(1, {'folder': 'Hidden', 'name': 'Hidden', 'templates': ['fixture']})
        self.historical_file('a.json', folder='Hidden')
        self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2))
        scan = self.runtime.dashboard.scan
        with patch.object(self.runtime.dashboard, 'scan', wraps=scan) as spy:
            response = self.member.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(spy.call_args.args[2]), {(self.project_id, 'a.json')})
        self.assertNotIn(hidden['id'], response.json['projects'])
        def changed_after_snapshot(*args):
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute('''UPDATE translator_editor_entries SET target_text=NULL
                    WHERE unit_id='one' AND document_id=(SELECT id FROM documents WHERE project_id=? AND file_key='a.json')''',
                    (self.project_id,))
                work.commit()
            return scan(*args)
        with patch.object(self.runtime.dashboard, 'scan', side_effect=changed_after_snapshot):
            before = self.member.get(self.url).json['projects'][self.project_id]['files']['a.json']
        after = self.member.get(self.url).json['projects'][self.project_id]['files']['a.json']
        self.assertEqual((before['status'], before['progress']), ('pending', 50))
        self.assertEqual((after['status'], after['progress']), ('error', 0))
        self.admin.delete(fixture.project_member_url(self.admin, 'Fixture', 2))
        with patch.object(self.runtime.dashboard, 'scan', wraps=scan) as spy:
            self.assertEqual(self.member.get(self.url).json['projects'], {})
        self.assertEqual(spy.call_args.args[2], {})

    def test_historical_source_and_recipe_changes_fail_closed_and_jobs_override_evidence(self):
        _, document_id = self.historical_file('a.json')
        path = self.folder / 'a.json'
        original = path.read_bytes()
        def state():
            return self.admin.get(self.url).json['projects'][self.project_id]['files']['a.json']
        self.assertEqual(state()['progress'], 50)
        path.write_bytes(original + b' ')
        self.assertEqual(state()['status'], 'error')
        path.write_bytes(original)
        recipe = self.runtime.templates.get_template('fixture').recipe
        with patch.dict(recipe, {'description': 'Changed recipe'}):
            self.assertEqual(state()['status'], 'error')
        self.assertEqual(state()['progress'], 50)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET source_text=NULL WHERE document_id=? AND unit_id='one'",
                                    (document_id,))
            work.commit()
        self.assertEqual(state()['status'], 'error')
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET source_text='Hello' WHERE document_id=? AND unit_id='one'",
                                    (document_id,))
            work.commit()
        job = self.runtime.jobs.create_file(self.project_id, 'a.json', {}, 'fixture', 1)
        with patch.object(self.runtime.dashboard, 'scan', wraps=self.runtime.dashboard.scan) as spy:
            current = state()
        self.assertEqual(current['job']['id'], job['id'])
        self.assertEqual(current['status'], 'processing')
        self.assertEqual(spy.call_args.args[2], {})

    def test_unimported_source_is_reclassified_when_size_changes_at_same_mtime(self):
        import os
        source = self.folder / 'a.json'
        source.write_text('{"entries":[]}', encoding='utf-8')
        stamp = source.stat()
        self.assertNotIn('a.json', self.admin.get(self.url).json['projects'][self.project_id]['files'])
        source.write_text('{"entries":[{"id":"one","text":"New source"}]}', encoding='utf-8')
        os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(self.admin.get(self.url).json['projects'][self.project_id]['files']['a.json']['status'], 'pending')

    def test_bulk_recipe_selection_preserves_choice_reassignment_and_acl(self):
        from scriptneko.adapters.format_files import GenericFileTemplate
        from scriptneko.services.edits import Actor
        other = self.runtime.templates.get_template('fixture').recipe | {'name': 'other'}
        other['config'] = {'mapping': other['config']['mapping'] | {'targets': ['/translation']},
                           'skip_existing_targets': True}
        self.runtime.templates.register_template('other', GenericFileTemplate(other))
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture', {'templates': ['fixture', 'other']})
        (self.folder / 'a.json').write_text(
            '{"entries":[{"id":"one","text":"Hello","translation":"Translated"}]}', encoding='utf-8')
        def adopt(name):
            plan = self.runtime.transfers.preview(Actor(1), self.project_id, {'source_key': 'a.json'}, recipe_name=name)
            self.runtime.transfers.apply(Actor(1), self.project_id, plan['id'],
                                         {change['key']: 'import' for change in plan['changes']})
        adopt('other')
        hidden = self.runtime.projects.create(1, {'folder': 'Hidden', 'name': 'Hidden', 'templates': ['fixture']})
        (self.runtime.paths.projects / 'Hidden/a.json').write_text('{"entries":[{"id":"one","text":"Hidden"}]}')
        self.runtime.review_documents.prepare(Actor(1), hidden['id'], {'source_key': 'a.json'})
        self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2))
        for client in (self.admin, self.member):
            with patch.object(self.runtime.dashboard, 'scan', wraps=self.runtime.dashboard.scan) as scan:
                response = client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['projects'][self.project_id]['files']['a.json']['status'], 'empty')
            choices = scan.call_args.args[1]
            self.assertEqual(choices[self.project_id, 'a.json'], 'other')
            self.assertEqual((hidden['id'], 'a.json') in choices, client is self.admin)
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture', {'templates': ['fixture']})
        self.assertNotIn('a.json', self.admin.get(self.url).json['projects'][self.project_id]['files'])
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture', {'templates': ['fixture', 'other']})
        adopt('fixture')
        self.assertEqual(self.admin.get(self.url).json['projects'][self.project_id]['files']['a.json']['status'], 'pending')
        self.admin.delete(fixture.project_member_url(self.admin, 'Fixture', 2))
        with patch.object(self.runtime.dashboard, 'scan', wraps=self.runtime.dashboard.scan) as scan:
            self.assertEqual(self.member.get(self.url).json['projects'], {})
        self.assertEqual(scan.call_args.args[1], {})
        # A restricted scan must not prune another actor's cached file states.
        self.assertIn('a.json', self.admin.get(self.url).json['projects'][hidden['id']]['files'])

    def test_disk_projection_progress_empty_output_and_public_contract(self):
        (self.folder / "empty.json").write_text('{"entries":[]}')
        from scriptneko.services.edits import Actor

        plan = self.runtime.transfers.preview(
            Actor(1), fixture.project_id(), {"source_key":"empty.json"}, recipe_name="fixture"
        )
        self.runtime.transfers.apply(Actor(1), fixture.project_id(), plan["id"], {})
        (self.folder / "nested").mkdir()
        (self.folder / "nested" / "done.json").write_text(
            '{"entries":[{"id":"done","text":"Done"}]}'
        )
        (self.folder / "nested" / "done.json.done").touch()
        output = self.folder / "output"
        output.mkdir()
        (output / "a.json.progress").write_text('["one"]')
        (output / "hidden.json").write_text(
            '{"entries":[{"id":"x","text":"Output only"}]}'
        )
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json
        project = data["projects"][self.project_id]
        self.assertEqual(
            project["stats"], {"total": 2, "done": 0, "error": 0, "processing": 0}
        )
        self.assertEqual(project["files"]["a.json"]["progress"], 0)
        self.assertEqual(project["files"]["empty.json"]["status"], "empty")
        self.assertEqual(project["files"]["nested/done.json"]["status"], "pending")
        self.assertNotIn("output/hidden.json", project["files"])
        document = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/dashboard.openapi.json"
            ).read_text(encoding="utf-8")
        )
        Draft202012Validator(
            {
                "$ref": "#/components/schemas/Dashboard",
                "components": document["components"],
            }
        ).validate(data)
        (self.folder / "a.json").unlink()
        self.assertNotIn(
            "a.json", self.admin.get(self.url).json["projects"][self.project_id]["files"]
        )

    def test_hidden_jobs_do_not_leak_activity_and_revocation_applies(self):
        job = self.runtime.jobs.create_file(
            *fixture_source(self.runtime, self.folder / "a.json"), {"BATCH_SIZE": 10}, "fixture", 1
        )
        before = self.member.get(self.url).json
        self.assertEqual(before["projects"], {})
        self.assertFalse(before["is_processing"])
        self.assertTrue(self.admin.get(self.url).json["is_processing"])
        member_url = fixture.project_member_url(self.admin, "Fixture", 2)
        self.assertEqual(self.admin.put(member_url).status_code, 204)
        data = self.member.get(self.url).json
        self.assertTrue(data["is_processing"])
        self.assertEqual(
            data["projects"][self.project_id]["files"]["a.json"]["job"]["id"], job["id"]
        )
        self.assertEqual(self.admin.delete(member_url).status_code, 204)
        self.assertFalse(self.member.get(self.url).json["is_processing"])
        self.assertEqual(self.member.get(self.url).json["projects"], {})

    def test_source_changes_refresh_empty_classification_without_manual_invalidation(self):
        from scriptneko.services.edits import Actor
        plan = self.runtime.transfers.preview(Actor(1), self.project_id,
                                             {'source_key':'a.json'}, recipe_name='fixture')
        self.runtime.transfers.apply(Actor(1), self.project_id, plan['id'],
                                     {change['key']:'import' for change in plan['changes']})
        def state():
            return self.admin.get(self.url).json['projects'][self.project_id]['files']['a.json']['status']
        self.assertEqual(state(), 'pending')
        (self.folder / 'a.json').write_text('{"entries":[]}', encoding='utf-8')
        self.assertEqual(state(), 'empty')
        (self.folder / 'a.json').write_text('{"entries":[{"id":"new","text":"New source"}]}', encoding='utf-8')
        self.assertEqual(state(), 'pending')

    def test_post_migration_progress_never_changes_dashboard(self):
        output = self.folder / "output"
        output.mkdir()
        marker = output / "a.json.progress"
        for value in ({"one": False, "two": False}, "one", ["one", {}],
                      ["one", True], ["one", 1.5], None):
            with self.subTest(value=value):
                marker.write_text(json.dumps(value), encoding="utf-8")
                self.runtime.dashboard_files.invalidate(fixture_project_id(self.runtime, "Fixture"))
                item = self.admin.get(self.url).json["projects"][self.project_id]["files"]["a.json"]
                self.assertEqual((item["status"], item["progress"]), ("pending", 0))

        marker.write_text('["one", "two"]', encoding="utf-8")
        self.runtime.dashboard_files.invalidate(fixture_project_id(self.runtime, "Fixture"))
        item = self.admin.get(self.url).json["projects"][self.project_id]["files"]["a.json"]
        self.assertEqual((item["status"], item["progress"]), ("pending", 0))
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.folder / "a.json"), {}, "fixture", 1)
        item = self.admin.get(self.url).json["projects"][self.project_id]["files"]["a.json"]
        self.assertEqual((item["status"], item["progress"]), ("processing", 0))
        self.assertEqual(item["job"]["id"], job["id"])
        self.assertEqual(marker.read_text(encoding="utf-8"), '["one", "two"]')

    def test_scanner_receives_only_visible_projects_and_response_uses_allowlists(self):
        self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        self.admin.put(fixture.project_member_url(self.admin, "Fixture", 2))
        projected = {
            (self.project_id, "a.json"): {
                "status": "error",
                "progress": 25,
                "error": "SECRET traceback",
                "password": "SECRET",
            },
            (fixture_project_id(self.runtime, 'Other'), "x.json"): {"status": "processing", "snapshot": "SECRET"},
        }
        with patch.object(
            self.runtime.dashboard, "scan", return_value=projected
        ) as scan:
            data = self.member.get(self.url).json
            self.assertEqual([p["folder"] for p in scan.call_args.args[0]], ["Fixture"])
            self.assertEqual(data["unassigned"], {})
            self.assertNotIn("Other", data["projects"])
            self.assertNotIn("SECRET", json.dumps(data))
        self.runtime.dashboard_files.states[("orphan-id", "a.json")] = {
            "status": "error",
            "progress": 5,
            "snapshot": "SECRET",
        }
        admin = self.admin.get(self.url).json
        self.assertEqual(admin["unassigned"], {})
        self.assertNotIn('SECRET', json.dumps(admin))

    def test_folder_reuse_cannot_inherit_jobs_or_scanner_state(self):
        job = self.runtime.jobs.create_file(self.project_id, 'a.json', {}, 'fixture', 1)
        self.assertEqual(self.admin.get(self.url).json['projects'][self.project_id]['files']['a.json']['job']['id'], job['id'])
        with self.runtime.project_work(write=True) as work:
            project = work.projects.get(self.project_id)
            work.connection.execute('UPDATE projects SET folder=?,storage_key=?,metadata=? WHERE id=?',
                ('MovedFixture','movedfixture',json.dumps(project.metadata | {'folder':'MovedFixture'}),self.project_id))
            other = work.projects.create({'folder':'Fixture','templates':['fixture']})
            work.commit()
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200)
        new = response.json['projects'][other.id]['files']['a.json']
        self.assertEqual(new['status'], 'pending')
        self.assertNotIn('job', new)

    def test_auth_database_and_scan_failures_never_return_partial_success(self):
        from scriptneko.adapters.persistence.dashboard import DashboardRepository

        self.assertEqual(self.app.test_client().get(self.url).status_code, 401)
        with patch.object(
            DashboardRepository,
            "projects",
            side_effect=sqlite3.OperationalError("SECRET path"),
        ):
            response = self.admin.get(self.url)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("SECRET", response.get_data(as_text=True))
        with patch(
            "scriptneko.adapters.dashboard_files.os.walk",
            side_effect=PermissionError("SECRET path"),
        ):
            response = self.admin.get(self.url)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("SECRET", response.get_data(as_text=True))
        fixture.data().active(1, False)
        self.assertEqual(self.admin.get(self.url).status_code, 401)
        routes = {r.rule for r in self.app.url_map.iter_rules()}
        self.assertNotIn("/status", routes)

    def test_latest_jobs_override_files_without_mutating_cache(self):
        job = self.runtime.jobs.create_file(
            *fixture_source(self.runtime, self.folder / "a.json"), {"BATCH_SIZE": 10}, "fixture", 1
        )
        for state, expected in [
            ("queued", "processing"),
            ("uncertain", "error"),
            ("export_pending", "error"),
            ("cancelled", "paused"),
            ("completed", "completed"),
        ]:
            with fixture.data().connection() as conn:
                conn.execute(
                    "UPDATE translation_jobs SET state=?,error_message=? WHERE id=?",
                    (state, "SECRET raw error", job["id"]),
                )
            response = self.admin.get(self.url).json
            item = response["projects"][self.project_id]["files"]["a.json"]
            self.assertEqual(item["status"], expected)
            self.assertEqual(item["job"]["state"], state)
            self.assertEqual(response["is_processing"], state == "queued")
            self.assertNotIn("SECRET", json.dumps(response))
            self.assertNotIn(
                "job", self.runtime.dashboard_files.states[(self.project_id, "a.json")]
            )

    def test_removed_recipe_prunes_projection_and_bad_progress_does_not_hide_input(
        self,
    ):
        output = self.folder / "output"
        output.mkdir()
        (output / "a.json.progress").write_text("invalid JSON")
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["projects"][self.project_id]["files"]["a.json"]["progress"], 0
        )
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"templates": []})
        self.assertEqual(
            self.admin.get(self.url).json["projects"][self.project_id]["files"], {}
        )
        self.assertNotIn((self.project_id, "a.json"), self.runtime.dashboard_files.states)
        self.assertEqual(self.admin.get("/status").status_code, 404)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
