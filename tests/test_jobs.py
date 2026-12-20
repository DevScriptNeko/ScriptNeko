"""Offline end-to-end queue contract, including actual worker process death."""
from fixture_data import fixture_source

from fixture_data import FixtureData

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import test_plugin_app as fixture
from scriptneko.sdk import PluginError
from scriptneko.adapters.persistence.jobs import JobRepository
from scriptneko.services.edits import Actor, Edit
from scriptneko.services.jobs import JobError


class JobsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.jobs = self.runtime.jobs
        self.path = self.runtime.paths.projects / "Fixture/a.json"
        self.path.write_text(
            json.dumps(
                {"entries": [{"id": "1", "text": "Hello"}, {"id": "2", "text": "Bye"}]}
            ),
            encoding="utf-8",
        )
        self.client = fixture.application.app.test_client()
        fixture.authenticate(self.client)
        self.now = 1000.0
        self.jobs.clock = lambda: self.now

    def create(self, **config):
        return self.jobs.create_file(
            *fixture_source(self.runtime, self.path), {"BATCH_SIZE": 10, **config}, "fixture", 1
        )

    def test_reused_project_folder_never_dispatches_the_previous_projects_job(self):
        job = self.create()
        with self.runtime.project_work(write=True) as work:
            project = work.projects.get(fixture.project_id())
            metadata = project.metadata | {"folder": "MovedFixture"}
            work.connection.execute(
                "UPDATE projects SET folder=?,storage_key=?,metadata=? WHERE id=?",
                ("MovedFixture", "movedfixture", json.dumps(metadata), project.id),
            )
            work.projects.create({"folder": "Fixture", "templates": ["fixture"]})
            work.commit()
        with patch.object(self.jobs, "execute", return_value={"1": "A", "2": "B"}) as provider:
            result = self.jobs.run_once(job["id"])
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["error_code"], "source_changed")
        provider.assert_not_called()

    def finish(self, identity):
        for _ in range(10):
            result = self.jobs.run_once(identity)
            if result and result["state"] not in {"queued", "running"}:
                return result
        self.fail("Job did not finish")

    def test_context_change_during_preparation_never_publishes_old_requests(self):
        prepare = self.jobs.prepare_file
        project_id, _ = fixture_source(self.runtime, self.path)
        def changed(*args):
            result = prepare(*args)
            current = self.runtime.project_configuration.read(1, project_id)
            self.runtime.project_configuration.update(1, project_id,
                {'revision':current['revision'], 'prompt':'New context after preparation', 'prompt_mode':'custom'})
            return result
        with patch.object(self.jobs, 'prepare_file', side_effect=changed), self.assertRaises(JobError) as caught:
            self.create()
        self.assertEqual(caught.exception.code, 'source_changed')
        self.assertEqual(self.jobs.list(), [])

    def test_new_document_registration_during_preparation_requires_a_fresh_selection(self):
        prepare = self.jobs.prepare_file
        def changed(*args):
            result = prepare(*args)
            FixtureData(self.runtime.paths.database).document('Fixture', 'a.json')
            return result
        with patch.object(self.jobs, 'prepare_file', side_effect=changed), self.assertRaises(JobError) as caught:
            self.create()
        self.assertEqual(caught.exception.code, 'source_changed')
        self.assertEqual(self.jobs.list(), [])

    def test_worker_decodes_only_the_next_batch_and_logs_the_full_total(self):
        from scriptneko.adapters.persistence import jobs as storage

        job = self.create(BATCH_SIZE=1)
        decoded = []
        record = storage.record

        def capture(row):
            if row is not None and 'job_id' in row.keys():
                decoded.append(row['position'])
            return record(row)

        with patch.object(storage, 'record', side_effect=capture), patch.object(
            self.jobs, 'execute', side_effect=[{'1': 'First'}, {'2': 'Second'}]
        ) as provider, patch.object(self.jobs, 'log') as log:
            result = self.finish(job['id'])
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(decoded, [0, 1])
        self.assertEqual(provider.call_count, 2)
        self.assertEqual(log.call_args.args[0], 'completed')
        self.assertEqual(log.call_args.kwargs['unit_count'], 2)

    def test_success_has_durable_progress_and_no_second_call_or_history(self):
        job = self.create()
        with patch.object(
            self.jobs, "execute", return_value={"1": "PRIVATE-TARGET-ONE", "2": "PRIVATE-TARGET-TWO"}
        ) as provider, patch.object(self.runtime.api_logger, "info") as log:
            self.assertEqual(self.finish(job["id"])["state"], "completed")
            self.assertIsNone(self.jobs.run_once(job["id"]))
            self.assertEqual(self.create()["id"], job["id"])
        self.assertEqual(provider.call_count, 1)
        events = [json.loads(call.args[0]) for call in log.call_args_list]
        self.assertEqual([event["event"] for event in events],
                         ["dispatched", "received", "applied", "completed"])
        allowed = {"event", "project_id", "job_id", "file_key", "provider",
                   "batch_id", "attempt_id", "time", "unit_count"}
        for event in events:
            self.assertEqual(set(event), allowed)
            self.assertEqual(event["project_id"], job["project_id"])
            self.assertEqual(event["job_id"], job["id"])
            self.assertEqual(event["file_key"], "a.json")
            self.assertEqual(event["provider"], job["provider"])
            self.assertEqual(event["unit_count"], 2)
        self.assertEqual({event["batch_id"] for event in events[:3]}, {events[0]["batch_id"]})
        self.assertEqual({event["attempt_id"] for event in events[:3]}, {events[0]["attempt_id"]})
        self.assertTrue(events[0]["attempt_id"])
        self.assertNotIn("PRIVATE-TARGET", json.dumps(events))
        self.assertNotIn("Hello", json.dumps(events))
        self.assertNotIn("Bye", json.dumps(events))
        with self.runtime.edit_work() as work:
            count = work.connection.execute(
                "SELECT COUNT(*) FROM translator_editor_history"
            ).fetchone()[0]
        self.runtime.editing.deliver()
        with self.runtime.edit_work() as work:
            self.assertEqual(
                work.connection.execute(
                    "SELECT COUNT(*) FROM translator_editor_history"
                ).fetchone()[0],
                count,
            )
        self.assertEqual(count, 2)

    def test_export_replay_restores_missing_output_without_another_provider_call(self):
        job = self.create()
        with patch.object(self.jobs, "execute", return_value={"1": "A", "2": ""}) as provider, \
                patch.object(self.runtime.api_logger, "info") as log:
            self.assertEqual(self.finish(job["id"])["state"], "completed")
            output = self.path.parent / "output/a.json"
            output.unlink()  # Generated file inside the disposable fixture.
            with self.runtime.edit_work() as work:
                event = json.loads(work.connection.execute(
                    "SELECT payload FROM edit_outbox WHERE json_extract(payload,'$.surface')='ai' ORDER BY rowid LIMIT 1"
                ).fetchone()[0])
                history_count = work.connection.execute(
                    "SELECT COUNT(*) FROM translator_editor_history"
                ).fetchone()[0]
            self.runtime.edit_exporter(event)
            self.runtime.edit_exporter(event)
            self.assertEqual([e["text"] for e in json.loads(
                output.read_text(encoding="utf-8"))["entries"]], ["A", ""])
            self.assertIsNone(self.jobs.run_once(job["id"]))
            provider.assert_called_once()
        self.assertEqual([json.loads(call.args[0])["event"] for call in log.call_args_list],
                         ["dispatched", "received", "applied", "completed"])
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                "SELECT COUNT(*) FROM translator_editor_history"
            ).fetchone()[0], history_count)

    def test_large_batch_export_failure_recovers_without_retranslating(self):
        self.path.write_text(json.dumps({'entries': [
            {'id': str(i), 'text': f'Source {i}'} for i in range(31)]}), encoding='utf-8')
        job = self.create(BATCH_SIZE=31)
        targets = {str(i): f'Target {i}' for i in range(31)}
        with patch.object(self.jobs, 'execute', return_value=targets) as provider, \
                patch.object(self.runtime.api_logger, 'info') as log:
            with patch.object(self.runtime.edit_exporter, 'artifact', side_effect=OSError('Disk unavailable')):
                self.assertEqual(self.finish(job['id'])['state'], 'export_pending')
            self.assertEqual([json.loads(call.args[0])['event'] for call in log.call_args_list],
                             ['dispatched', 'received', 'applied'])
            self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json')), 31)
            self.now += 10
            with patch.object(self.runtime.edit_exporter, 'artifact',
                              wraps=self.runtime.edit_exporter.artifact) as render:
                self.assertEqual(self.finish(job['id'])['state'], 'completed')
            self.assertLessEqual(render.call_count, 2)
            provider.assert_called_once()
        self.assertEqual([json.loads(call.args[0])['event'] for call in log.call_args_list],
                         ['dispatched', 'received', 'applied', 'completed'])
        self.assertEqual(json.loads(log.call_args.args[0])['unit_count'], 31)
        output = json.loads((self.path.parent / 'output/a.json').read_text(encoding='utf-8'))
        self.assertEqual({r['id']: r['text'] for r in output['entries']}, targets)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                'SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 31)

    def test_sidecars_added_after_migration_never_change_new_jobs(self):
        marker = self.path.parent / 'output/a.json.progress'
        marker.parent.mkdir(exist_ok=True)
        marker.write_text('["1", "2"]', encoding='utf-8')
        self.path.with_name(self.path.name + '.done').touch()
        job = self.create()
        self.assertEqual(job['completed_units'], 0)
        with patch.object(self.jobs, 'execute', return_value={'1': '', '2': 'Translated'}) as provider:
            self.assertEqual(self.finish(job['id'])['state'], 'completed')
        provider.assert_called_once()
        self.assertEqual(marker.read_text(encoding='utf-8'), '["1", "2"]')

    def test_atomic_claim_admits_only_one_worker_and_rejects_expired_owner(self):
        job = self.create()

        def claim(owner):
            with self.runtime.edit_work(write=True) as work:
                repo = JobRepository(work.connection)
                repo.recover(self.now)
                row = repo.claim(owner, self.now, 10)
                work.commit()
                return row

        with ThreadPoolExecutor(2) as executor:
            rows = list(executor.map(claim, ["a", "b"]))
        self.assertEqual(sum(r is not None for r in rows), 1)
        self.now += 11
        winner = claim("c")
        self.assertEqual(winner["id"], job["id"])
        with self.runtime.edit_work() as work, self.assertRaises(JobError):
            JobRepository(work.connection).owner(
                job["id"], next(r for r in rows if r)["lease_owner"], self.now
            )

    def test_rate_limit_backoff_is_bounded_timeout_requires_explicit_confirmation(self):
        job = self.create(MAX_RETRIES=1)
        with patch.object(
            self.jobs,
            "execute",
            side_effect=PluginError("secret must not persist", True, code="rate_limit"),
        ) as provider:
            self.assertEqual(self.jobs.run_once(job["id"])["state"], "queued")
            self.assertIsNone(self.jobs.run_once(job["id"]))
            self.now += 3
            self.assertEqual(self.jobs.run_once(job["id"])["state"], "failed")
            self.assertEqual(provider.call_count, 2)
        with self.assertRaises(JobError):
            self.jobs.control(job["id"], 1, "resume")
        self.jobs.control(job["id"], 1, "resume", confirm_retry=True)
        with patch.object(self.jobs, "execute", side_effect=TimeoutError("secret")) as provider:
            result = self.jobs.run_once(job["id"])
            self.now += 1000
            self.assertIsNone(self.jobs.run_once(job["id"]))
        provider.assert_called_once()
        self.assertEqual(result["state"], "uncertain")
        self.assertNotIn("secret", json.dumps(result))
        with self.runtime.edit_work() as work:
            attempts = work.connection.execute(
                'SELECT state,error_code FROM translation_attempts ORDER BY number'
            ).fetchall()
        self.assertEqual([(row['state'], row['error_code']) for row in attempts],
                         [('failed', 'rate_limit'), ('failed', 'rate_limit'), ('uncertain', 'timeout')])
        response = self.client.post("/api/v1/jobs/" + job["id"] + "/resume", json={"revision": result["revision"], "operation_id": "fixture-uncertain-resume", "confirm_retry": False})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["code"], "confirmation")

    def test_uncertain_network_attempt_never_retries_automatically(self):
        job = self.create(MAX_RETRIES=5)
        with patch.object(self.jobs, 'execute', side_effect=PluginError(
            'NEVER-LOG-SECRET', True, code='network', uncertain=True
        )) as provider, patch.object(self.runtime.api_logger, 'info') as log:
            result = self.jobs.run_once(job['id'])
            self.now += 1000
            self.assertIsNone(self.jobs.run_once(job['id']))
        provider.assert_called_once()
        self.assertEqual(result['state'], 'uncertain')
        with self.runtime.edit_work() as work:
            attempt = work.connection.execute(
                'SELECT state,error_code FROM translation_attempts'
            ).fetchone()
        self.assertEqual((attempt['state'], attempt['error_code']), ('uncertain', 'network'))
        events = [json.loads(call.args[0]) for call in log.call_args_list]
        self.assertEqual([event['event'] for event in events], ['dispatched', 'network'])
        self.assertNotIn('NEVER-LOG-SECRET', json.dumps(events))

    def test_pause_during_call_retains_response_without_applying_and_resumes_without_call(
        self,
    ):
        job = self.create()

        def response(*args):
            self.jobs.control(job["id"], 1, "pause")
            return {"1": "A", "2": "B"}

        with patch.object(self.jobs, "execute", side_effect=response):
            self.assertEqual(self.jobs.run_once(job["id"])["state"], "paused")
        self.assertTrue(
            all(
                e["target_text"] is None
                for e in self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))
            )
        )
        self.jobs.control(job["id"], 1, "resume")
        with patch.object(
            self.jobs, "execute", side_effect=AssertionError("Cannot bill again")
        ) as provider:
            self.assertEqual(self.finish(job["id"])["state"], "completed")
        provider.assert_not_called()

    def test_cancel_during_call_does_not_apply_and_timeout_pause_stays_uncertain(self):
        job = self.create()

        def response(*args):
            self.jobs.control(job["id"], 1, "cancel")
            return {"1": "A", "2": "B"}

        with patch.object(self.jobs, "execute", side_effect=response):
            self.assertEqual(self.jobs.run_once(job["id"])["state"], "cancelled")
        self.assertTrue(
            all(
                e["target_text"] is None
                for e in self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))
            )
        )
        job = self.jobs.create_file(*fixture_source(self.runtime, self.path), {}, "fixture", 1, fresh=True)

        def timeout(*args):
            self.jobs.control(job["id"], 1, "pause")
            raise TimeoutError()

        with patch.object(self.jobs, "execute", side_effect=timeout):
            self.assertEqual(self.jobs.run_once(job["id"])["state"], "uncertain")

    def test_saved_response_conflict_never_overwrites_later_manual_edit(self):
        job = self.create()

        def respond(*args):
            entry = self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))[0]
            self.runtime.edits.apply(
                Actor(1),
                [
                    Edit(
                        entry["project_id"],
                        entry["document_id"],
                        entry["id"],
                        0,
                        {"target_text": "Manual"},
                    )
                ],
                "manual-operation-12345",
            )
            return {"1": "A", "2": "B"}

        with patch.object(self.jobs, "execute", side_effect=respond):
            result = self.jobs.run_once(job["id"])
        self.assertEqual(result["error_code"], "conflict")
        self.jobs.control(job["id"], 1, "resume", confirm_retry=True)
        with patch.object(self.jobs, "execute") as provider:
            self.assertEqual(self.jobs.run_once(job["id"])["error_code"], "conflict")
        provider.assert_not_called()
        self.assertEqual(
            self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))[0]["target_text"],
            "Manual",
        )
        self.assertEqual(
            self.client.get("/api/v1/jobs/" + job["id"] + "?include_result=true").json[
                "results"
            ][0]["result"],
            {"1": "A", "2": "B"},
        )

    def test_source_recipe_and_permissions_are_revalidated_before_dispatch(self):
        job = self.create()
        self.path.write_text('{"entries":[]}', encoding="utf-8")
        with patch.object(self.jobs, "execute") as provider:
            self.assertEqual(
                self.jobs.run_once(job["id"])["error_code"], "source_changed"
            )
        provider.assert_not_called()
        fixture.authenticate(self.client, admin=False)
        for path in ["/api/v1/jobs", "/api/v1/jobs/" + job["id"]]:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/v1/jobs/" + job["id"] + "/resume", json={"confirm_retry": True}
            ).status_code,
            403,
        )

    def test_snapshot_freezes_request_settings_but_does_not_persist_secrets(self):
        job = self.create(
            PLUGINS={
                "deepseek": {
                    "enabled": True,
                    "settings": {"model": "frozen", "api_key": ["NEVER-SERIALIZE"]},
                }
            }
        )
        with self.runtime.edit_work() as work:
            repo = JobRepository(work.connection)
            row, batch = repo.get(job["id"]), repo.batches(job["id"])[0]
        self.assertNotIn("NEVER-SERIALIZE", json.dumps(row))
        self.assertEqual(row["snapshot"]["settings"]["model"], "frozen")
        self.runtime.config.update({"PLUGINS": {"deepseek": {"enabled": True,
            "settings": {"model": "changed", "api_key": ["ROTATED-SECRET"]}}}})
        from scriptneko.sdk import TranslationResponse
        with patch.object(
            self.runtime.plugins, "generate", return_value=TranslationResponse("1::A\n2::B")
        ) as execute:
            self.jobs.execute(row, batch, 1)
        _, request, config = execute.call_args.args
        self.assertEqual(request.user, batch["snapshot"]["request"]["user"])
        self.assertEqual(config["PLUGINS"]["deepseek"]["settings"]["model"], "frozen")
        self.assertEqual(config["PLUGINS"]["deepseek"]["settings"]["api_key"], ["ROTATED-SECRET"])

    def test_custom_job_request_persists_and_dispatches_actual_languages_and_wire_contract(self):
        from scriptneko.sdk import TranslationResponse
        identity = fixture.project_id()
        current = self.runtime.project_configuration.read(1, identity)
        prompt = "  Locally approved batch translation instructions\n"
        self.runtime.project_configuration.update(1, identity, {
            "revision": current["revision"], "source_locale": "ja", "target_locale": "de",
            "prompt_mode": "custom", "prompt": prompt, "story_context": "Story reference.",
        })
        job = self.create()
        with self.runtime.edit_work() as work:
            repo = JobRepository(work.connection)
            row, batch = repo.get(job["id"]), repo.batches(job["id"])[0]
        with patch.object(self.runtime.plugins, "generate", return_value=TranslationResponse("1::A\n2::B")) as provider:
            self.assertEqual(self.jobs.execute(row, batch, 1), {"1": "A", "2": "B"})
        request = provider.call_args.args[1]
        self.assertIn("PROJECT INSTRUCTIONS:\n" + prompt, request.system)
        self.assertEqual((request.source_locale, request.target_locale), ("ja", "de"))
        self.assertIn("Translate dialogue from ja to de.", request.system)
        self.assertEqual(request.system.count("HOST TRANSLATION CONTRACT"), 1)
        self.assertEqual(request.system.count("ID::TRANSLATION"), 1)
        self.assertEqual(request.system, batch["snapshot"]["request"]["system"])

    def test_provider_upgrade_blocks_queued_snapshot_before_network_or_edits(self):
        manifest = self.runtime.plugins.records['deepseek']['manifest']
        # Model the manifest loaded by the previous release, only in this
        # disposable runtime. No installed plugin file is changed.
        with patch.dict(manifest, version='1.1.0'):
            job = self.create()
        with patch.object(self.runtime.plugins, 'generate') as network:
            result = self.jobs.run_once(job['id'])
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['error_code'], 'provider_changed')
        network.assert_not_called()
        with self.runtime.edit_work() as work:
            self.assertEqual(JobRepository(work.connection).get(job['id'])['snapshot']['version'], '1.1.0')
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 0)

    def test_all_batches_use_one_project_context_without_browser_identity(self):
        from flask import session

        prompt = self.path.parent / "prompt.txt"
        prompt.write_text("Initial rules", encoding="utf-8")
        fixture.data().adopt_context('Fixture', self.runtime.paths.projects)
        context = self.runtime.project_configuration.context

        def read(*args):
            value = context(*args)
            prompt.write_text("Later rules", encoding="utf-8")
            return value

        with self.runtime.app.test_request_context():
            session["user_id"] = 999
            with patch.object(self.runtime.project_configuration, "context", side_effect=read) as read:
                prepared = self.jobs.prepare_file(*fixture_source(self.runtime, self.path), {"BATCH_SIZE": 1}, "fixture")
        self.assertEqual(read.call_count, 1)
        self.assertEqual(len(prepared["batches"]), 2)
        systems = []
        for batch in prepared["batches"]:
            request = batch["snapshot"]["request"]
            self.assertIn("PROJECT INSTRUCTIONS:\nInitial rules", request["system"])
            self.assertNotIn("Later rules", request["system"])
            self.assertEqual(request["system"].count("HOST TRANSLATION CONTRACT"), 1)
            systems.append(request["system"])
            self.assertIsNone(request["actor_id"])
        self.assertEqual(systems[0], systems[1])

    def test_dispatch_uses_job_owner_and_runtime_under_another_app_context(self):
        from flask import Flask, session
        from types import SimpleNamespace
        from unittest.mock import Mock
        from scriptneko.sdk import TranslationResponse
        from scriptneko.sdk._scope import current

        job = self.create()
        with self.runtime.edit_work() as work:
            repo = JobRepository(work.connection)
            row, batch = repo.get(job["id"]), repo.batches(job["id"])[0]
        other = Flask("unrelated-application")
        other.secret_key = "test-only"
        other_plugins = Mock()
        other.extensions["scriptneko"] = SimpleNamespace(plugins=other_plugins)
        observations = []

        def generate(provider, request, settings):
            invocation = current.get()
            observations.append(invocation)
            self.assertEqual(request.actor_id, row["actor_id"])
            self.assertEqual(request.attempt, 1)
            self.assertEqual(request.batch_id, batch["id"])
            self.assertFalse(invocation.cancellation.requested)
            return TranslationResponse("1::A\n2::B")

        with other.test_request_context():
            session["user_id"] = 999
            with patch.object(self.runtime.plugins, "generate", side_effect=generate), \
                    patch.object(self.runtime.plugins, "emit") as emit:
                self.assertEqual(self.jobs.execute(row, batch, 2), {"1": "A", "2": "B"})
            self.assertIsNone(current.get())
        other_plugins.generate.assert_not_called()
        self.assertEqual([call.args[0] for call in emit.call_args_list],
                         ["translation.before", "translation.after"])
        for call in emit.call_args_list:
            self.assertEqual(call.args[1]["user_id"], row["actor_id"])
            self.assertEqual(call.args[1]["batch_id"], batch["id"])
            self.assertEqual(call.args[1]['project_id'],row['project_id'])
            self.assertNotIn('project',call.args[1])
        self.assertEqual((observations[0].project_id, observations[0].actor_id,
                          observations[0].request_id, observations[0].surface),
                         (row['project_id'], row["actor_id"], batch["id"], "translator"))

    def test_actual_process_death_during_dispatch_and_after_response(self):
        # The child opens this synthetic installation; it never connects to an API.
        job = None
        for phase in ("dispatch", "response"):
            if phase == "response":
                self.jobs.control(job["id"], 1, "cancel")
            job = self.jobs.create_file(
                *fixture_source(self.runtime, self.path), {}, "fixture", 1, fresh=phase == "response"
            )
            code = """
import faulthandler, os, sys
from scriptneko import create_app
app = create_app(sys.argv[1], environ={}, testing=True)
# Keep the worker's deadline independent of cold imports and app startup.
faulthandler.dump_traceback_later(20, exit=True)
r = app.extensions['scriptneko']
r.jobs.clock = lambda: 1000.0
def provider(*args):
    if sys.argv[3] == 'dispatch': os._exit(27)
    return {'1':'A','2':'B'}
r.jobs.execute = provider
original = r.jobs.validate
calls = 0
def validate(*args):
    global calls
    calls += 1
    if sys.argv[3] == 'response' and calls == 2: os._exit(28)
    return original(*args)
r.jobs.validate = validate
with r.context(): r.jobs.run_once(sys.argv[2])
"""
            # E10 enforces one owner of an installation. Simulate a real
            # handover instead of opening two application runtimes at once.
            directory = self.runtime.paths.root
            self.runtime.close()
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    code,
                    str(self.runtime.paths.root),
                    job["id"],
                    phase,
                ],
                capture_output=True,
                timeout=180,  # Outer bound includes discovery of all bundled resources.
            )
            self.assertEqual(
                result.returncode, 27 if phase == "dispatch" else 28, result.stderr
            )
            from scriptneko import create_app
            self.runtime = create_app(directory, environ={}, testing=True).extensions['scriptneko']
            self.enterContext(self.runtime.context())
            self.addCleanup(self.runtime.close)
            self.jobs = self.runtime.jobs
            self.jobs.clock = lambda: self.now
            self.now = 1700
            with patch.object(
                self.jobs, "execute", side_effect=AssertionError("Unexpected billing")
            ) as provider:
                result = self.jobs.run_once(job["id"])
                if phase == "dispatch":
                    self.assertIsNone(result)
                    self.assertEqual(self.jobs.get(job["id"])["state"], "uncertain")
                else:
                    self.assertEqual(self.finish(job["id"])["state"], "completed")
            provider.assert_not_called()
            self.now = 1000

    def test_failed_receiver_does_not_starve_export_or_other_events(self):
        job = self.create()
        with patch.object(
            self.runtime.editing, "observe", side_effect=RuntimeError("offline")
        ):
            with patch.object(self.jobs, "execute", return_value={"1": "A", "2": "B"}):
                self.assertEqual(self.finish(job["id"])["state"], "completed")
        output = json.loads(
            (self.path.parent / "output/a.json").read_text(encoding="utf-8")
        )
        self.assertEqual([e["text"] for e in output["entries"]], ["A", "B"])
        with self.runtime.edit_work() as work:
            self.assertEqual(
                work.connection.execute(
                    "SELECT COUNT(*) FROM event_deliveries WHERE receiver='export' AND delivered_at IS NOT NULL"
                ).fetchone()[0],
                2,
            )
        with patch.object(
            self.runtime,
            "edit_exporter",
            side_effect=AssertionError("Export already acknowledged"),
        ) as export:
            self.runtime.editing.deliver()
        export.assert_not_called()

    def test_retention_is_reviewable_preserves_history_and_skips_nonterminal_jobs(self):
        self.runtime.job_retention.clock = lambda: future
        def scope():
            response = self.client.get('/api/v1/jobs/retention-scope')
            self.assertEqual(response.status_code,200,response.json)
            return response.json

        job = self.create()
        future = self.now + 100 * 86400
        self.assertEqual(scope()["count"], 0)
        with patch.object(self.jobs, "execute", return_value={"1": "A", "2": "B"}):
            self.finish(job["id"])
        self.assertEqual(scope()["count"], 1)
        with self.runtime.edit_work() as work:
            self.assertIsNotNone(
                JobRepository(work.connection).batches(job["id"])[0]["result"]
            )
        command = {k:scope()[k] for k in ('days','cutoff','revision')}
        command['operation_id'] = 'fixture-retention-operation'
        self.assertEqual(self.client.post('/api/v1/jobs/retention',json=command).status_code,200)
        self.assertEqual(self.jobs.get(job["id"])["completed_units"], 2)
        self.assertEqual(self.jobs.get(job["id"])["progress"], 100)
        with self.runtime.edit_work() as work:
            self.assertIsNone(
                JobRepository(work.connection).batches(job["id"])[0]["result"]
            )
            self.assertEqual(
                work.connection.execute(
                    "SELECT COUNT(*) FROM translator_editor_history"
                ).fetchone()[0],
                2,
            )
        self.assertEqual(scope()["count"], 0)

    def test_export_retry_reuses_artifact_and_global_start_resumes_pause(self):
        job = self.create()
        self.jobs.control(job["id"], 1, "pause")
        from uuid import uuid4
        command = {'operation_id':uuid4().hex}
        for _ in range(10):
            response = self.client.post('/api/v1/job-queue/start',json=command)
            self.assertEqual(response.status_code,200,response.json)
            if response.json['state']=='completed': break
        self.assertEqual(response.json['state'],'completed')
        self.assertEqual(self.jobs.get(job["id"])["state"], "queued")
        with patch.object(self.jobs, "execute", return_value={"1": "A", "2": "B"}):
            self.finish(job["id"])
        with self.runtime.edit_work() as work:
            events = [json.loads(row[0]) for row in work.connection.execute(
                "SELECT payload FROM edit_outbox ORDER BY rowid")]
            before = work.connection.execute(
                "SELECT COUNT(*) FROM export_artifacts"
            ).fetchone()[0]
        self.assertEqual(self.runtime.edit_exporter.receive_many(events), {e['event_id'] for e in events})
        self.assertEqual(self.runtime.edit_exporter.receive_many(events), {e['event_id'] for e in events})
        with self.runtime.edit_work() as work:
            self.assertEqual(
                work.connection.execute(
                    "SELECT COUNT(*) FROM export_artifacts"
                ).fetchone()[0],
                before,
            )

    def test_global_pause_during_provider_saves_result_and_resume_never_redispatches(self):
        from uuid import uuid4
        job = self.create()
        def provider(*args):
            scope = self.client.get('/api/v1/job-queue/pause-scope').json
            response = self.client.post('/api/v1/job-queue/pause',json={
                'revision':scope['revision'],'operation_id':uuid4().hex})
            self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(response.json['pause_requested'],1)
            return {'1':'Saved','2':'Also saved'}
        with patch.object(self.jobs,'execute',side_effect=provider) as generate:
            self.assertEqual(self.jobs.run_once(job['id'])['state'],'paused')
            self.jobs.control(job['id'],1,'resume')
            self.assertEqual(self.finish(job['id'])['state'],'completed')
            generate.assert_called_once()
        self.assertEqual([entry['target_text'] for entry in self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))],['Saved','Also saved'])

    def test_supervisor_caps_submissions_and_logs_contain_only_identifiers(self):
        from concurrent.futures import Future
        from unittest.mock import Mock

        pool = Mock()
        pool.submit.side_effect = lambda *args: Future()
        with patch.object(self.runtime, "executor", return_value=pool):
            self.jobs.tick()
            self.jobs.tick()
        self.assertEqual(pool.submit.call_count, self.jobs.capacity)
        job = self.create()
        with patch.object(self.runtime.api_logger, "info") as log:
            with patch.object(
                self.jobs, "execute", side_effect=TimeoutError("NEVER-LOG-SECRET")
            ):
                self.jobs.run_once(job["id"])
        values = [json.loads(call.args[0]) for call in log.call_args_list]
        self.assertTrue(values)
        self.assertNotIn("NEVER-LOG-SECRET", json.dumps(values))
        self.assertNotIn("Hello", json.dumps(values))
        self.assertTrue(all(v["job_id"] == job["id"] for v in values))

    def test_recipe_change_and_revoked_owner_stop_before_billing(self):
        job = self.create()
        self.runtime.templates.get_template("fixture").recipe["description"] = "Changed"
        with patch.object(self.jobs, "execute") as provider:
            self.assertEqual(
                self.jobs.run_once(job["id"])["error_code"], "source_changed"
            )
        provider.assert_not_called()

    def test_public_job_responses_validate_against_published_schema(self):
        from pathlib import Path
        from jsonschema import Draft202012Validator

        schema = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/jobs.openapi.json"
            ).read_text(encoding="utf-8")
        )
        components = schema["components"]
        job = self.create()
        for url, name in [
            ("/api/v1/jobs", "JobList"),
            ("/api/v1/jobs/" + job["id"], "JobDetail"),
        ]:
            validator = Draft202012Validator(
                {"$ref": "#/components/schemas/" + name, "components": components}
            )
            result = self.client.get(url)
            self.assertEqual(result.status_code, 200)
            validator.validate(result.json)

    def test_revoked_owner_stops_before_billing(self):
        job = self.create()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute(
                "UPDATE translator_users SET is_active=0 WHERE id=1"
            )
            work.commit()
        with patch.object(self.jobs, "execute") as provider:
            self.assertEqual(self.jobs.run_once(job["id"])["error_code"], "forbidden")
        provider.assert_not_called()

    def test_unauthorized_creation_does_not_import_source_as_a_side_effect(self):
        from scriptneko.services.edits import EditError

        with self.assertRaises(EditError):
            self.jobs.create_file(*fixture_source(self.runtime, self.path), {}, "fixture", 2)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json")), [])
        self.assertEqual(self.jobs.list(), [])

    def test_changing_parallel_limit_drains_calls_before_resizing_pool(self):
        from concurrent.futures import Future
        from unittest.mock import Mock

        pool = Mock()
        pool.submit.side_effect = lambda *args: Future()
        with patch.object(self.runtime, "executor", return_value=pool):
            self.jobs.tick()
            old_capacity = self.jobs.capacity
            self.runtime.config.update({"max_parallel": 2})
            self.jobs.tick()
            self.assertEqual(pool.submit.call_count, old_capacity)
            pool.shutdown.assert_not_called()
            for future in self.jobs.futures:
                future.set_result(None)
            self.jobs.tick()
            self.assertEqual(self.jobs.capacity, 2)
            self.assertEqual(pool.submit.call_count, old_capacity + 2)
            pool.shutdown.assert_called_once_with(wait=True)

    def test_concurrent_creation_returns_already_completed_job_without_second_charge(
        self,
    ):
        original = self.runtime.project_configuration.context
        entered = False
        first = None

        def prepare(*args, **kwargs):
            nonlocal entered, first
            if not entered:
                entered = True
                first = self.create()
                self.finish(first["id"])
            return original(*args, **kwargs)

        with patch.object(self.runtime.project_configuration, "context", side_effect=prepare):
            with patch.object(
                self.jobs, "execute", return_value={"1": "A", "2": "B"}
            ) as provider:
                second = self.create()
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(second["state"], "completed")
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(len(self.jobs.list()), 1)
