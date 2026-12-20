"""Versioned account administration uses isolated real databases and sessions."""

import json
from pathlib import Path
from jsonschema import Draft202012Validator, ValidationError
import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.base = "/api/v1/users"

    def test_create_list_pagination_and_no_secrets(self):
        response = self.admin.post(
            self.base,
            json={
                "username": "New <literal>",
                "password": "fixture-password",
                "role": "translator",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["username"], "New <literal>")
        self.assertEqual(
            self.admin.get(response.headers["Location"]).json, response.json
        )
        self.assertIsNotNone(
            fixture.verify_credentials("New <literal>", "fixture-password")
        )
        page = self.admin.get(self.base + "?limit=1&offset=1").json
        self.assertEqual(
            (page["total"], len(page["items"]), page["items"][0]["id"]), (3, 1, 2)
        )
        fixture.data().grant(2, "Fixture", 1)
        fixture.data().assign_roles(2, "Fixture", ["editor"])
        user = self.admin.get(self.base + "/2").json
        project_id = fixture.project_id()
        self.assertEqual(user["projects"], [project_id])
        self.assertEqual(user["project_roles"], {project_id: ["editor"]})
        self.assertNotIn("password", json.dumps(self.admin.get(self.base).json))
        document = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/accounts.openapi.json"
            ).read_text(encoding="utf-8")
        )
        for name, value in [("User", user), ("UserPage", page)]:
            Draft202012Validator(
                {
                    "$ref": "#/components/schemas/" + name,
                    "components": document["components"],
                }
            ).validate(value)

    def test_project_projection_uses_ids_and_preserves_roles_without_membership(self):
        projects = fixture.application.projects
        first = fixture.project_id()
        second = projects.create(1, {"folder": first, "name": "ID-shaped folder"})["id"]
        projects.assign(1, first, 2, roles=["editor"])
        projects.assign(1, second, 2, roles=["proofreader"])
        user = self.admin.get(self.base + "/2").json
        self.assertEqual(user["projects"], sorted([first, second]))
        self.assertEqual(user["project_roles"], {first: ["editor"], second: ["proofreader"]})

        # Removing access keeps explicit roles, but their key is still the ID.
        projects.assign(1, second, 2, remove=True)
        user = self.admin.get(self.base + "/2").json
        self.assertEqual(user["projects"], [first])
        self.assertEqual(user["project_roles"], {first: ["editor"], second: ["proofreader"]})
        self.assertEqual(
            next(item for item in self.admin.get(self.base).json["items"] if item["id"] == 2),
            user,
        )
        projects.retire(1, second, delete_folder=False)
        self.assertEqual(self.admin.get(self.base + "/2").json["project_roles"], {first: ["editor"]})

    def test_accounts_schema_rejects_folder_values_keys_and_alias_fields(self):
        document = json.loads(
            (Path(__file__).resolve().parents[1] / "schemas/accounts.openapi.json").read_text(encoding="utf-8")
        )
        validator = Draft202012Validator({
            "$ref": "#/components/schemas/User", "components": document["components"],
        })
        user = self.admin.get(self.base + "/2").json
        validator.validate(user)
        for values in (
            {"projects": ["Fixture"]},
            {"project_roles": {"Fixture": ["editor"]}},
            {"project_folders": ["Fixture"]},
            {"projects": [fixture.project_id(), fixture.project_id()]},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                validator.validate(user | values)

    def test_project_projection_hides_retained_historical_acl_on_tombstones(self):
        runtime = fixture.application
        identity = runtime.projects.create(1, {"folder": "HistoricalACL", "name": "Historical ACL"})["id"]
        runtime.projects.retire(1, identity, delete_folder=False)
        # V26 preserves historical relations. Seed one against its retained ID;
        # production use cases reject writes to retired projects.
        with runtime.project_work(write=True) as work:
            work.projects.grant(identity, 2, 1)
            work.projects.set_roles(identity, 2, ["proofreader"])
            work.commit()
        with runtime.project_work() as work:
            self.assertTrue(work.projects.has_access(2, identity))
            self.assertEqual(work.projects.roles(identity, 2), ["proofreader"])
        user = self.admin.get(self.base + "/2").json
        self.assertNotIn(identity, user["projects"])
        self.assertNotIn(identity, user["project_roles"])
        self.assertEqual(self.member.get("/api/v1/projects").json["items"], [])
        self.assertEqual(self.member.get("/api/v1/projects/" + identity).status_code, 404)

    def test_routes_match_schema_and_failed_password_write_preserves_credentials(self):
        import sqlite3

        document = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/accounts.openapi.json"
            ).read_text(encoding="utf-8")
        )
        for path, operations in document["paths"].items():
            rules = [
                rule
                for rule in self.app.url_map.iter_rules()
                if rule.rule.replace("<int:user_id>", "{user_id}") == path
            ]
            self.assertTrue(rules, path)
            methods = set().union(*(rule.methods for rule in rules))
            for method in operations.keys() - {"parameters"}:
                self.assertIn(method.upper(), methods)
        with fixture.data().connection() as conn:
            conn.execute(
                "CREATE TRIGGER reject_password BEFORE UPDATE OF password_hash ON translator_users BEGIN SELECT RAISE(ABORT, 'synthetic password failure'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.admin.put(self.base + "/2/password", json={"password": "new-fixture-password"})
        self.assertIsNotNone(
            fixture.verify_credentials(
                "fixture-member", "fixture-only-member-password"
            )
        )
        self.assertEqual(self.member.get("/api/v1/account").status_code, 200)

    def test_validation_conflict_and_missing_targets(self):
        for body in (
            [1],
            {},
            {"username": 42, "password": "long-fixture-password"},
            {"username": "abc", "password": []},
            {"username": "abc", "password": "short"},
            {"username": "abc", "password": "long-fixture-password", "role": "editor"},
            {"username": "abc", "password": "long-fixture-password", "unexpected": True},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.admin.post(self.base, json=body).status_code, 400)
        self.assertEqual(
            self.admin.post(
                self.base,
                json={"username": "fixture-admin", "password": "new-fixture-password"},
            ).status_code,
            409,
        )
        for suffix, body in [
            ("/9999/activation", {"active": False}),
            ("/9999/password", {"password": "new-fixture-password"}),
        ]:
            self.assertEqual(
                self.admin.put(self.base + suffix, json=body).status_code, 404
            )
        self.assertEqual(self.admin.get(self.base + "/9999").status_code, 404)
        for active in ("false", None, 1, []):
            self.assertEqual(
                self.admin.put(
                    self.base + "/2/activation", json={"active": active}
                ).status_code,
                400,
            )
        self.assertEqual(
            self.admin.put(
                self.base + "/1/activation", json={"active": False}
            ).status_code,
            409,
        )
        self.assertTrue(fixture.credential_user(2)["is_active"])
        for query in ("limit=0", "offset=-1", "limit=no", "limit=101"):
            self.assertEqual(self.admin.get(self.base + "?" + query).status_code, 400)

    def test_revocation_password_and_activation_persist(self):
        self.assertEqual(self.member.get("/api/v1/account").status_code, 200)
        self.assertEqual(
            self.admin.put(
                self.base + "/2/password", json={"password": "replacement-password"}
            ).status_code,
            200,
        )
        self.assertEqual(self.member.get("/api/v1/account").status_code, 401)
        self.assertIsNone(
            fixture.verify_credentials(
                "fixture-member", "fixture-only-member-password"
            )
        )
        self.assertIsNotNone(
            fixture.verify_credentials("fixture-member", "replacement-password")
        )
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(
            self.admin.put(
                self.base + "/2/activation", json={"active": False}
            ).status_code,
            200,
        )
        self.assertEqual(self.member.get("/api/v1/account").status_code, 401)
        self.assertIsNone(
            fixture.verify_credentials("fixture-member", "replacement-password")
        )
        self.assertEqual(
            self.admin.put(
                self.base + "/2/activation", json={"active": True}
            ).status_code,
            200,
        )
        self.assertIsNotNone(
            fixture.verify_credentials("fixture-member", "replacement-password")
        )

    def test_admin_policy_csrf_and_removed_routes(self):
        for client, status in ((self.member, 403), (self.app.test_client(), 401)):
            self.assertEqual(client.get(self.base).status_code, status)
            self.assertEqual(
                client.post(
                    self.base, json={"username": "Blocked", "password": "test-password"}
                ).status_code,
                status,
            )
            self.assertEqual(
                client.put(
                    self.base + "/2/password", json={"password": "test-password"}
                ).status_code,
                status,
            )
        self.assertEqual(
            self.admin.put(
                self.base + "/2/activation",
                json={"active": False},
                headers={"X-CSRF-Token": "wrong"},
            ).status_code,
            403,
        )
        fixture.data().active(1, False)
        self.assertEqual(self.admin.get(self.base).status_code, 401)
        routes = {r.rule for r in self.app.url_map.iter_rules()}
        for route in (
            "/admin/users",
            "/admin/users/create",
            "/admin/users/<int:uid>/password",
            "/admin/users/<int:uid>/toggle",
        ):
            self.assertNotIn(route, routes)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
