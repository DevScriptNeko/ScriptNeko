"""One glossary across editor, review, configuration and provider context."""
from fixture_data import fixture_project_id

from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch
from itsdangerous.timed import TimestampSigner
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.services.edits import Actor


class GlossaryScenarios:
    def setUp(self):
        # These scenarios cover glossary CAS/access, never cookie age. A saved
        # Linux failure observed original SignatureExpired with signing UTC
        # ~0.97s ahead of observer UTC. Use one signing/verification instant;
        # real account revocation, session clocks and age-security suites stay.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = (self.app.test_client() for _ in range(3))
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.base = "/api/v1/projects/" + self.project
        self.url = self.base + "/glossary"
        self.review = self.base + "/review/glossary"
        self.config = self.base + "/configuration"
        self.folder = self.runtime.paths.projects / "Fixture"
        self.admin.put(self.base + "/members/2")

    def write(self, terms, before=None, client=None, url=None):
        before = before or self.admin.get(self.url).json
        return (client or self.admin).put(
            url or self.url, json={"revision": before["revision"], "terms": terms}
        )

    @staticmethod
    def row(term="Hello", translation="Czesc", notes="Note", identity="first"):
        return dict(id=identity, term=term, translation=translation, notes=notes)

    def test_reads_never_adopt_or_delete_sources_and_adoption_preserves_evidence(self):
        with fixture.data().connection() as conn:
            conn.execute(
                "INSERT INTO translator_glossary(project_folder,term,translation,notes,created_by) VALUES ('Fixture','Hello','DB translation','Keep note',1),('Fixture','Only DB','Keep','DB note',1)"
            )
            original = [
                dict(row) for row in conn.execute("SELECT * FROM translator_glossary")
            ]
        path = self.folder / "glossary.csv"
        path.write_text("Hello,CSV translation\nOnly CSV,Added\n", encoding="utf-8")
        content = path.read_bytes()
        fixture.data().adopt_context('Fixture', self.runtime.paths.projects)
        before = self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))
        for url in (self.url, self.review):
            response = self.admin.get(url)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(
                [r["term"] for r in response.json["terms"]],
                ["Hello", "Only DB", "Only CSV"],
            )
            self.assertEqual(response.json["terms"][0]["notes"], "Keep note")
            self.assertEqual(
                response.json["conflicts"],
                [
                    dict(
                        term="Hello",
                        previous="DB translation",
                        selected="CSV translation",
                    )
                ],
            )
        self.assertEqual(before, self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture")))
        self.assertEqual(path.read_bytes(), content)
        state = self.admin.get(self.url).json
        result = self.write(state["terms"], state)
        self.assertEqual(result.status_code, 200)
        saved = self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))["_glossaries"]["pairs"][
            "en:pl"
        ]
        self.assertNotIn('sources', saved)
        with fixture.data().connection() as conn:
            evidence = json.loads(conn.execute('SELECT evidence FROM context_import_attempts WHERE project_id=? ORDER BY id DESC LIMIT 1', (self.project,)).fetchone()[0])
        self.assertEqual(evidence['database'], original)
        self.assertIn('glossary.csv', evidence['files'])
        path.write_text("Hello,Stale external change\n", encoding="utf-8")
        self.assertEqual(self.admin.get(self.url).json, result.json)
        self.assertEqual(
            self.runtime.project_configuration.context(fixture_project_id(self.runtime, "Fixture"))["glossary"][0][
                "trans"
            ],
            "CSV translation",
        )
        with fixture.data().connection() as conn:
            self.assertEqual(
                [
                    dict(row)
                    for row in conn.execute("SELECT * FROM translator_glossary")
                ],
                original,
            )

    def test_configuration_editor_review_and_provider_share_one_value_and_notes(self):
        old = self.admin.get(self.config).json
        self.assertEqual(self.write([self.row()]).status_code, 200)
        config = self.admin.get(self.config).json
        self.assertEqual(config["glossary"], [{"term": "Hello", "trans": "Czesc"}])
        self.assertNotEqual(old["revision"], config["revision"])
        stale = self.admin.patch(
            self.config, json={"revision": old["revision"], "glossary": []}
        )
        self.assertEqual(stale.status_code, 409)
        result = self.admin.patch(
            self.config,
            json={
                "revision": config["revision"],
                "glossary": [{"term": "Hello", "trans": "Updated"}],
            },
        )
        self.assertEqual(result.status_code, 200, result.json)
        terms = self.member.get(self.review).json["terms"]
        self.assertEqual(terms, [self.row(translation="Updated")])
        from scriptneko.domain.translation import build_request

        request = build_request(
            [("one", "N", "Hello", None)], {}, "Fixture/a.json", "offline",
            self.runtime.project_configuration.context(fixture_project_id(self.runtime, "Fixture")), project_id=self.project,
        )
        self.assertIn("Updated", request.system)
        terms[0]["term"] = "Renamed"
        result = self.write(terms, client=self.member, url=self.review)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            self.admin.get(self.config).json["glossary"],
            [{"term": "Renamed", "trans": "Updated"}],
        )
        self.assertEqual(result.json["terms"][0]["id"], "first")
        self.assertEqual(result.json["terms"][0]["notes"], "Note")

    def test_configuration_revision_protects_notes_absent_from_its_table(self):
        self.write([self.row()])
        before = self.admin.get(self.config).json
        self.write([self.row(notes="New note from another author")])
        current = self.admin.get(self.config).json
        self.assertEqual(before["glossary"], current["glossary"])
        self.assertNotEqual(before["glossary_revision"], current["glossary_revision"])
        self.assertNotEqual(before["revision"], current["revision"])
        result = self.admin.patch(
            self.config, json={"revision": before["revision"], "glossary": []}
        )
        self.assertEqual(result.status_code, 409)
        self.assertEqual(
            self.admin.get(self.url).json["terms"][0]["notes"],
            "New note from another author",
        )

    def test_conditional_retry_concurrent_writes_and_commit_rollback(self):
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        before = response.json
        desired = [self.row()]
        first = self.write(desired, before)
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(self.write(desired, before).json, first.json)
        self.assertEqual(
            self.write([self.row(translation="Stale")], before).status_code, 409
        )
        before = first.json

        def change(value):
            try:
                return self.runtime.glossary.replace(
                    Actor(1),
                    self.project,
                    {
                        "revision": before["revision"],
                        "terms": [self.row(translation=value)],
                    },
                )["success"]
            except ValueError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(change, ["A", "B"]))
        self.assertCountEqual(results, [True, "conflict"])
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        before = response.json
        with patch.object(
            ProjectsUnitOfWork, "commit", side_effect=sqlite3.OperationalError("secret")
        ):
            failed = self.write([], before)
        self.assertEqual(failed.status_code, 503)
        self.assertNotIn("secret", failed.get_data(as_text=True))
        self.assertEqual(self.admin.get(self.url).json, before)

    def test_pair_switch_clear_and_old_files_cannot_resurrect_terms(self):
        (self.folder / "glossary.csv").write_text("Hello,Seed\n", encoding="utf-8")
        self.write([self.row()])
        old = self.admin.get(self.url).json
        config = self.admin.get(self.config).json
        self.admin.patch(
            self.config,
            json={
                "revision": config["revision"],
                "target_locale": "de",
                "prompt_mode": "default",
            },
        )
        self.assertEqual(self.admin.get(self.url).json["terms"], [])
        self.assertEqual(self.write([self.row()], old).status_code, 409)
        self.write([self.row(translation="Deutsch")])
        config = self.admin.get(self.config).json
        self.admin.patch(
            self.config, json={"revision": config["revision"], "target_locale": "pl"}
        )
        self.assertEqual(self.admin.get(self.url).json["terms"], [self.row()])
        self.assertEqual(self.write([]).status_code, 200)
        self.assertEqual(self.admin.get(self.url).json["terms"], [])
        self.assertEqual(self.admin.get(self.config).json["glossary"], [])

    def test_current_guest_member_policy_revocation_scope_and_removed_routes(self):
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=True)
        before = self.guest.get(self.url).json
        self.assertEqual(
            self.write([self.row()], before, client=self.guest).status_code, 200
        )
        self.assertEqual(self.guest.get(self.review).status_code, 401)
        self.assertEqual(self.guest.get(self.config).status_code, 401)
        fixture.patch_guest_policy(
            self.admin, "Fixture", allow_guest_edit=True, password="new-fixture-password"
        )
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        self.admin.delete(self.base + "/members/2")
        self.assertEqual(self.member.get(self.review).status_code, 403)
        other = self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})[
            "id"
        ]
        self.assertEqual(
            self.member.get("/api/v1/projects/" + other + "/glossary").status_code, 403
        )
        for path, method in [
            ("/editor/Fixture/api/glossary", "GET"),
            ("/editor/Fixture/api/glossary", "POST"),
            ("/editor/Fixture/api/glossary/1", "PUT"),
            ("/editor/Fixture/api/glossary/1", "DELETE"),
            ("/glossary/Fixture", "GET"),
            ("/glossary/Fixture", "POST"),
            ("/glossary/Fixture/1", "DELETE"),
        ]:
            self.assertEqual(self.admin.open(path, method=method).status_code, 404)

    def test_malformed_limits_and_corrupt_seeds_do_not_become_empty_success(self):
        before = self.admin.get(self.url).json
        for terms in (
            None,
            {},
            [self.row(term="")],
            [self.row(identity="<img>")],
            [self.row(), self.row()],
            [self.row(notes="\ud800")],
            [self.row(translation="x" * 100001)],
            [dict(self.row(), folder="Other")],
        ):
            result = self.write(terms, before)
            self.assertEqual(result.status_code, 400, result.json)
        self.assertEqual(
            self.admin.put(self.url, json={"revision": "bad", "terms": []}).status_code,
            400,
        )
        self.assertEqual(self.admin.get(self.url + "?folder=Other").status_code, 400)
        self.assertEqual(
            self.admin.put(
                self.url,
                json={"revision": before["revision"], "terms": []},
                headers={"X-CSRF-Token": ""},
            ).status_code,
            403,
        )
        self.assertEqual(self.admin.get(self.url).json, before)
        for data in (b"\xff", b"one,two,three\n", b"A,B\nA,C\n"):
            (self.folder / "glossary.csv").write_bytes(data)
            self.assertEqual(self.admin.get(self.url).json, before)
        self.assertEqual(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Fixture'))['_glossaries']['version'], 2)

    def test_managed_configuration_precedes_csv_and_malformed_canonical_data_fails_closed(
        self,
    ):
        before = self.admin.get(self.config).json
        self.admin.patch(
            self.config,
            json={
                "revision": before["revision"],
                "glossary": [{"term": "Hello", "trans": "Managed"}],
            },
        )
        (self.folder / "glossary.csv").write_bytes(b"\xff")
        self.assertEqual(
            self.admin.get(self.url).json["terms"][0]["translation"], "Managed"
        )
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"_glossaries": {"version": 99, "pairs": {}}}
        )
        self.assertEqual(self.admin.get(self.url).status_code, 503)
        self.assertEqual(self.admin.get(self.config).status_code, 503)

    def test_live_contract(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/glossary.openapi.json"
            ).read_text(encoding="utf-8")
        )
        for url in (self.url, self.review):
            response = self.admin.get(url)
            Draft202012Validator(
                {
                    "$ref": "#/components/schemas/Glossary",
                    "components": schema["components"],
                }
            ).validate(response.json)
            self.assertEqual(response.headers["Cache-Control"], "no-store")


class LocalGlossaryTests(GlossaryScenarios, fixture.AppTestCase):
    profile = "local"


class TeamGlossaryTests(GlossaryScenarios, fixture.AppTestCase):
    profile = "team"
