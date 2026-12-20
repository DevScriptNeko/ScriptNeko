"""Durable controls on disposable local/team jobs. Never calls an AI provider."""
from fixture_data import fixture_source

from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
import uuid
from unittest.mock import patch
import test_plugin_app as fixture
from scriptneko.adapters.persistence.job_controls import JobControlsWork
from scriptneko.services.job_controls import JobControls


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.path = self.runtime.paths.projects / "Fixture/a.json"
        self.path.write_text(json.dumps({"entries": [{"id": "1", "text": "Hello"}]}))
        self.job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, "fixture", 1)
        self.url = "/api/v1/jobs/" + self.job["id"]
        self.read = f"/api/v1/projects/{self.project}/translation-job"

    def command(self, **changes):
        return (
            dict(
                revision=self.runtime.jobs.get(self.job["id"])["revision"],
                operation_id=uuid.uuid4().hex,
                confirm_retry=False,
            )
            | changes
        )

    def test_latest_job_follows_project_identity_after_folder_reuse(self):
        with self.runtime.project_work(write=True) as work:
            project = work.projects.get(self.project)
            metadata = project.metadata | {"folder": "MovedFixture"}
            work.connection.execute(
                "UPDATE projects SET folder=?,storage_key=?,metadata=? WHERE id=?",
                ("MovedFixture", "movedfixture", json.dumps(metadata), self.project),
            )
            other = work.projects.create({"folder": "Fixture", "templates": ["fixture"]})
            work.commit()
        original = self.client.get(self.read, query_string={"file_key": "a.json"})
        reused = self.client.get(f"/api/v1/projects/{other.id}/translation-job",
                                 query_string={"file_key": "a.json"})
        self.assertEqual(original.status_code, 200)
        self.assertEqual(original.json["job"]["id"], self.job["id"])
        self.assertIsNone(reused.json["job"])

    def test_read_schema_pause_and_receipt_survives_service_recreation(self):
        result = self.client.get(self.read, query_string={"file_key": "a.json"})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["job"]["id"], self.job["id"])
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        command = self.command()
        first = self.client.post(self.url + "/pause", json=command)
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(first.json["job"]["state"], "paused")
        self.assertGreater(first.json["job"]["revision"], command["revision"])
        self.runtime.job_controls = JobControls(
            lambda **kw: JobControlsWork(self.runtime.paths.database, **kw),
            self.runtime.self_account,
        )
        replay = self.client.post(self.url + "/pause", json=command)
        self.assertEqual(replay.json, first.json | {"replayed": True})
        from jsonschema import Draft202012Validator

        schema = json.loads((fixture.ROOT / "schemas/jobs.openapi.json").read_text())
        for name, value in [("JobCommand", command), ("JobCommandReceipt", first.json)]:
            Draft202012Validator(
                {
                    "$ref": "#/components/schemas/" + name,
                    "components": schema["components"],
                }
            ).validate(value)

    def test_old_receipt_does_not_pause_resumed_or_newer_job(self):
        command = self.command()
        first = self.client.post(self.url + "/pause", json=command).json
        self.runtime.jobs.control(self.job["id"], 1, "resume")
        self.assertTrue(
            self.client.post(self.url + "/pause", json=command).json["replayed"]
        )
        self.assertEqual(self.runtime.jobs.get(self.job["id"])["state"], "queued")
        self.runtime.jobs.control(self.job["id"], 1, "cancel")
        newer = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, "fixture", 1, fresh=True)
        self.assertNotEqual(newer["id"], self.job["id"])
        self.assertEqual(
            self.client.post(self.url + "/pause", json=command).json,
            first | {"replayed": True},
        )
        self.assertEqual(self.runtime.jobs.get(newer["id"])["state"], "queued")

    def test_stale_revision_detects_aba_and_never_retargets_latest(self):
        command = self.command()
        self.runtime.jobs.control(self.job["id"], 1, "pause")
        self.runtime.jobs.control(self.job["id"], 1, "resume")
        response = self.client.post(self.url + "/pause", json=command)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(self.runtime.jobs.get(self.job["id"])["state"], "queued")
        self.assertGreater(
            self.runtime.jobs.get(self.job["id"])["revision"], command["revision"]
        )

    def test_operation_identity_cannot_change_action_actor_or_payload(self):
        command = self.command()
        self.assertEqual(
            self.client.post(self.url + "/pause", json=command).status_code, 200
        )
        for action, body in [
            ("resume", command),
            ("pause", command | {"confirm_retry": True}),
        ]:
            self.assertEqual(
                self.client.post(self.url + "/" + action, json=body).status_code, 409
            )
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET role='admin' WHERE id=2")
        other = self.app.test_client()
        fixture.authenticate(other, admin=False)
        self.assertEqual(other.post(self.url + "/pause", json=command).status_code, 409)
        self.assertEqual(self.runtime.jobs.get(self.job["id"])["state"], "paused")

    def test_uncertain_confirmation_preserves_saved_result_and_never_dispatches(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute(
                "UPDATE translation_jobs SET state='uncertain' WHERE id=?",
                (self.job["id"],),
            )
            work.connection.execute(
                "UPDATE translation_batches SET state='received',result=? WHERE job_id=?",
                (json.dumps({"1": "Saved"}), self.job["id"]),
            )
            work.commit()
        command = self.command()
        with patch.object(self.runtime.jobs, "execute") as provider:
            result = self.client.post(self.url + "/resume", json=command)
            self.assertEqual(
                (result.status_code, result.json["code"]), (409, "confirmation")
            )
            self.assertEqual(
                self.client.post(
                    self.url + "/resume", json=command | {"confirm_retry": True}
                ).status_code,
                200,
            )
            provider.assert_not_called()
        with self.runtime.edit_work() as work:
            batch = work.connection.execute(
                "SELECT state,result FROM translation_batches WHERE job_id=?",
                (self.job["id"],),
            ).fetchone()
            self.assertEqual(
                (batch["state"], json.loads(batch["result"])),
                ("received", {"1": "Saved"}),
            )

    def test_receipt_failure_rolls_back_state_and_redacts_database_error(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute(
                "CREATE TRIGGER reject_job_receipt BEFORE INSERT ON job_control_operations BEGIN SELECT RAISE(ABORT,'PRIVATE_DB_VALUE'); END"
            )
            work.commit()
        result = self.client.post(self.url + "/pause", json=self.command())
        self.assertEqual(result.status_code, 503, result.json)
        self.assertNotIn("PRIVATE_DB_VALUE", result.text)
        self.assertEqual(self.runtime.jobs.get(self.job["id"]), self.job)

    def test_concurrent_duplicate_changes_once(self):
        command = self.command()
        clients = [self.app.test_client() for _ in range(2)]
        for client in clients:
            fixture.authenticate(client)
        with ThreadPoolExecutor(2) as pool:
            responses = list(
                pool.map(
                    lambda client: client.post(self.url + "/pause", json=command),
                    clients,
                )
            )
        self.assertEqual([r.status_code for r in responses], [200, 200])
        self.assertEqual(sorted(r.json["replayed"] for r in responses), [False, True])
        self.assertEqual(
            self.runtime.jobs.get(self.job["id"])["revision"], self.job["revision"] + 1
        )

    def test_revoked_session_after_http_guard_cannot_mutate_or_replay(self):
        command = self.command()
        self.assertEqual(
            self.client.post(self.url + "/pause", json=command).status_code, 200
        )
        control = self.runtime.job_controls.control

        def revoke(*args):
            with self.runtime.sessions.work(write=True) as work:
                work.connection.execute(
                    "UPDATE browser_sessions SET revoked=1 WHERE user_id=1"
                )
                work.commit()
            return control(*args)

        with patch.object(self.runtime.job_controls, "control", side_effect=revoke):
            result = self.client.post(self.url + "/pause", json=command)
        self.assertEqual(result.status_code, 401, result.json)
        self.assertNotIn("job", result.json)

    def test_validation_permissions_csrf_and_removed_stop(self):
        for body in [
            {},
            self.command(revision=True),
            self.command(operation_id="short"),
            self.command(confirm_retry=1),
            self.command() | {"extra": 1},
        ]:
            self.assertEqual(
                self.client.post(self.url + "/pause", json=body).status_code, 400
            )
        self.assertEqual(
            self.client.post(self.url + "/pause?x=1", json=self.command()).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                self.url + "/pause", data="x" * 2049, content_type="application/json"
            ).status_code,
            413,
        )
        self.assertEqual(
            self.client.post(
                self.url + "/pause",
                json=self.command(),
                headers={"X-CSRF-Token": "wrong"},
            ).status_code,
            403,
        )
        for admin, status in [(None, 401), (False, 403)]:
            client = self.app.test_client()
            if admin is not None:
                fixture.authenticate(client, admin=admin)
            self.assertEqual(
                client.post(self.url + "/pause", json=self.command()).status_code,
                status,
            )
            self.assertEqual(
                client.get(self.read + "?file_key=a.json").status_code, status
            )
        for query in [
            "file_key=a.json&file_key=b.json",
            "file_key=../bad",
            "file_key=a.json&extra=1",
            "",
        ]:
            self.assertEqual(self.client.get(self.read + "?" + query).status_code, 400)
        self.assertIsNone(
            self.client.get(self.read + "?file_key=missing.json").json["job"]
        )
        self.assertEqual(
            self.client.post("/file/stop/Fixture/a.json", json={}).status_code, 404
        )
        self.assertEqual(
            self.client.post(
                "/file/control", json={"key": "Fixture/a.json", "action": "pause"}
            ).status_code,
            404,
        )
        self.assertEqual(self.runtime.jobs.get(self.job["id"])["state"], "queued")

    def test_pause_during_provider_retains_result_then_resume_uses_no_second_call(self):
        def provider(*args):
            result = self.client.post(self.url + "/pause", json=self.command())
            self.assertEqual(result.status_code, 200, result.json)
            self.assertTrue(result.json["job"]["cancel_requested"])
            return {"1": "Saved"}

        with patch.object(
            self.runtime.jobs, "execute", side_effect=provider
        ) as generate:
            paused = self.runtime.jobs.run_once(self.job["id"])
            self.assertEqual(paused["state"], "paused")
            self.assertEqual(
                self.client.post(self.url + "/resume", json=self.command()).status_code,
                200,
            )
            self.runtime.jobs.run_once(self.job["id"])
            generate.assert_called_once()
        self.assertEqual(
            self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))[0]["target_text"], "Saved"
        )


class LocalJobControlTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamJobControlTests(Scenarios, fixture.AppTestCase):
    profile = "team"
