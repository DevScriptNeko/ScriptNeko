"""Versioned statistics: real access policy, consistent read and final reauthorization."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import json
import re
import sqlite3
import time
import test_plugin_app as fixture
from scriptneko.adapters.persistence.statistics import StatisticsRepository
from scriptneko.services.edits import Actor, EditError


class Scenarios:
    def setUp(self):
        # These cases test access and snapshots, not cookie age. The original
        # Linux verifier observed a cookie signed 0.71 seconds in the future.
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, "Fixture", 1)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.base = fixture.statistics_url("Fixture", "")
        self.runtime.editing.import_units(
            Actor(1),
            *FixtureData(self.runtime.paths.database).document("Fixture", "Bob's.json"),
            [
                {
                    "unit_id": "one",
                    "source_text": "Hello 😀",
                    "speaker": "<literal>",
                    "order": 0,
                }
            ],
        )

    def test_public_private_guest_current_viewer_and_html_context(self):
        self.assertEqual(self.guest.get(self.base + "page").status_code, 401)
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=True)
        self.assertEqual(self.guest.get("/editor/Fixture/").status_code, 200)
        self.assertEqual(self.guest.get(self.base + "page").status_code, 401)
        self.assertEqual(self.guest.get("/editor/Fixture/stats").status_code, 302)
        body = self.member.get(self.base + "page").json
        self.assertEqual(body["project_id"], self.project)
        self.assertEqual(body["user"], {"edits": 0, "comments": 0})
        with fixture.data().connection() as conn:
            conn.execute(
                "UPDATE translator_users SET username=? WHERE id=2", ("Current <name>",)
            )
            conn.commit()
        # A service reads the current username, never a caller-provided or cached session name.
        body = self.runtime.statistics.read(Actor(2), self.project, "page")
        self.assertEqual(body["username"], "Current <name>")
        fixture.authenticate(self.member, admin=False)
        fixture.data().revoke(2, "Fixture")
        self.assertEqual(self.member.get(self.base + "page").status_code, 403)
        fixture.patch_project_features(self.admin, "Fixture", stats_public=True)
        self.assertEqual(self.member.get(self.base + "page").status_code, 200)
        public = self.guest.get(self.base + "page")
        self.assertIsNone(public.json["user"])
        self.assertIsNone(public.json["username"])
        self.assertEqual(public.headers["Cache-Control"], "no-store")
        html = self.guest.get("/editor/Fixture/stats")
        bootstrap = json.loads(
            re.search(
                r'id="page-bootstrap">(.*?)</script>', html.get_data(as_text=True), re.S
            )[1]
        )
        self.assertEqual(
            bootstrap,
            {"folder": "Fixture", "projectId": self.project, "isLoggedIn": False},
        )
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
            conn.commit()
        with self.assertRaises(EditError) as error:
            self.runtime.statistics.read(Actor(2), self.project, "page")
        self.assertEqual(error.exception.code, "forbidden")

    def test_publication_and_membership_revoked_during_aggregate(self):
        original = StatisticsRepository.summary
        for public in (True, False):
            fixture.patch_project_features(self.admin, "Fixture", stats_public=public)
            fixture.data().grant(2, "Fixture", 1)

            def aggregate(repo, project_id):
                result = original(repo, project_id)

                def revoke():
                    with self.runtime.project_work(write=True) as work:
                        if public:
                            work.projects.patch(self.project, {"stats_public": False})
                        else:
                            work.projects.revoke(self.project, 2)
                        work.commit()

                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(revoke).result(timeout=5)
                return result

            with patch.object(StatisticsRepository, "summary", aggregate):
                response = (self.guest if public else self.member).get(
                    self.base + "summary"
                )
            self.assertEqual(response.status_code, 401 if public else 403)
            self.assertNotIn("overview", response.json)

    def test_aggregate_uses_one_snapshot_when_entries_change(self):
        original = StatisticsRepository.summary

        def aggregate(repo, project_id):
            first = original(repo, project_id)

            def write():
                with self.runtime.project_work(write=True) as work:
                    work.connection.execute(
                        "UPDATE translator_editor_entries SET target_text=? WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)",
                        ("Changed", project_id),
                    )
                    work.commit()

            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(write).result(timeout=5)
            self.assertEqual(original(repo, project_id), first)
            return first

        with patch.object(StatisticsRepository, "summary", aggregate):
            result = self.admin.get(self.base + "summary")
        self.assertEqual(result.json["overview"]["translated"], 0)
        self.assertEqual(
            self.admin.get(self.base + "summary").json["overview"]["translated"], 1
        )

    def test_validation_removed_routes_and_retired_project(self):
        for view in ("summary", "page"):
            for query in ("?user_id=1", "?folder=Other", "?limit=2"):
                self.assertEqual(
                    self.member.get(self.base + view + query).status_code, 400
                )
            self.assertEqual(
                self.admin.post(self.base + view, json={}).status_code, 405
            )
        for old in ("stats", "page_stats"):
            self.assertEqual(
                self.admin.get("/editor/Fixture/api/" + old).status_code, 404
            )
        for actor, identity, view in [
            (Actor(True), self.project, "page"),
            (Actor(-1), self.project, "page"),
            (Actor(1), "\ud800", "page"),
            (Actor(1), self.project, "unknown"),
        ]:
            with self.assertRaises(EditError) as error:
                self.runtime.statistics.read(actor, identity, view)
            self.assertEqual(error.exception.code, "invalid")
        self.assertEqual(self.guest.get("/editor/Unknown/stats").status_code, 404)
        with self.runtime.project_work(write=True) as work:
            work.projects.retire(work.projects.get(self.project))
            work.commit()
        self.assertEqual(self.admin.get(self.base + "summary").status_code, 404)
        self.assertEqual(self.guest.get("/editor/Fixture/stats").status_code, 404)

    def test_database_failure_is_safe_on_both_views_and_html(self):
        for view in ("summary", "page"):
            with patch.object(
                StatisticsRepository,
                view,
                side_effect=sqlite3.OperationalError("private database location"),
            ):
                response = self.admin.get(self.base + view)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json["code"], "unavailable")
            self.assertNotIn("private", response.get_data(as_text=True))
        with patch.object(
            self.runtime.statistics,
            "page_context",
            side_effect=sqlite3.OperationalError("private"),
        ):
            response = self.admin.get("/editor/Fixture/stats")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.get_data(as_text=True))

    def test_openapi_matches_populated_empty_and_error_responses(self):
        from jsonschema import Draft202012Validator

        schema = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/statistics.openapi.json"
            ).read_text(encoding="utf-8")
        )
        self.runtime.projects.create(1, {"folder": "Empty", "name": "Empty"})
        for folder in ("Fixture", "Empty"):
            for view, name in [("summary", "Summary"), ("page", "Page")]:
                value = self.admin.get(fixture.statistics_url(folder, view)).json
                Draft202012Validator(
                    schema | {"$ref": "#/components/schemas/" + name}
                ).validate(value)
        for response in [
            self.guest.get(self.base + "page"),
            self.admin.get(self.base + "page?user_id=1"),
        ]:
            Draft202012Validator(
                schema | {"$ref": "#/components/schemas/Error"}
            ).validate(response.json)
        with self.member.session_transaction() as stored:
            stored["auth_stamp"] = "expired"
        response = self.member.get(self.base + "page")
        self.assertEqual(response.status_code, 401)
        Draft202012Validator(schema | {"$ref": "#/components/schemas/Error"}).validate(
            response.json
        )


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
