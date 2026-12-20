"""Versioned role API: policy, validation, atomic writes and no legacy routes."""
from fixture_data import fixture_project_id

import sqlite3
import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.identity = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.url = f"/api/v1/projects/{self.identity}/members/2/roles"

    def state(self):
        return (
            fixture.project_member(2, "Fixture"),
            sorted(fixture.data().project_roles(2, "Fixture")),
        )

    def test_roles_grant_and_revoke_without_changing_global_defaults(self):
        fixture.data().seed_global_roles(2, ["translator"])
        response = self.admin.put(
            self.url, json={"roles": ["editor", "proofreader", "editor"]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"roles": ["editor", "proofreader"]})
        self.assertEqual(self.state(), (True, ["editor", "proofreader"]))
        self.assertEqual(
            self.admin.get(self.url).json["roles"], ["editor", "proofreader"]
        )
        users = self.admin.get("/api/v1/users").json["items"]
        self.assertEqual(
            sorted(next(u for u in users if u["id"] == 2)["project_roles"][self.identity]),
            ["editor", "proofreader"],
        )
        self.assertEqual(self.member.get(fixture.file_catalog_url("Fixture")).status_code, 200)
        self.assertEqual(self.admin.put(self.url, json={"roles": []}).status_code, 200)
        self.assertEqual(self.state(), (False, []))
        self.assertEqual(fixture.data().global_roles(2), ["translator"])
        self.assertEqual(self.admin.get(self.url).json["roles"], [])
        self.assertEqual(self.member.get(fixture.file_catalog_url("Fixture")).status_code, 403)

    def test_invalid_roles_never_clear_or_grant_access(self):
        for payload in (
            {},
            {"roles": None},
            {"roles": ""},
            {"roles": ["unknown"]},
            {"roles": [True]},
            {"roles": [{}]},
            {"roles": [], "folder": "Other"},
            [1],
        ):
            with self.subTest(payload=payload):
                self.runtime.projects.assign(1, self.identity, 2, roles=["editor"])
                self.assertEqual(
                    self.admin.put(self.url, json=payload).status_code, 400
                )
                self.assertEqual(self.state(), (True, ["editor"]))
        self.assertEqual(
            self.admin.put(
                self.url, json={"roles": []}, headers={"X-CSRF-Token": "wrong"}
            ).status_code,
            403,
        )
        self.assertEqual(self.state(), (True, ["editor"]))

    def test_missing_retired_and_inactive_targets(self):
        missing_user = f"/api/v1/projects/{self.identity}/members/9999/roles"
        self.assertEqual(self.admin.get(missing_user).status_code, 404)
        self.assertEqual(
            self.admin.put(missing_user, json={"roles": ["editor"]}).status_code, 404
        )
        fixture.data().active(2, False)
        self.assertEqual(
            self.admin.put(self.url, json={"roles": ["editor"]}).status_code, 404
        )
        self.assertEqual(self.admin.put(self.url, json={"roles": []}).status_code, 200)
        self.assertEqual(self.admin.get(self.url).status_code, 200)
        for identity in ("0" * 32, self.identity):
            if identity == self.identity:
                self.runtime.projects.retire(1, self.identity, delete_folder=False)
            url = f"/api/v1/projects/{identity}/members/2/roles"
            self.assertEqual(self.admin.get(url).status_code, 404)
            self.assertEqual(self.admin.put(url, json={"roles": []}).status_code, 404)

    def test_only_active_admin_can_read_or_write_roles(self):
        fixture.data().grant(2, "Fixture", 1)
        fixture.set_guest_policy("Fixture", allow_guest_edit=True)
        for client, status in ((self.member, 403), (self.guest, 401)):
            self.assertEqual(client.get(self.url).status_code, status)
            self.assertEqual(
                client.put(self.url, json={"roles": ["editor"]}).status_code, status
            )
        fixture.data().active(1, False)
        self.assertEqual(
            self.admin.put(self.url, json={"roles": ["editor"]}).status_code, 401
        )
        self.assertEqual(self.state(), (True, []))

    def test_database_failure_rolls_back_roles_and_membership_together(self):
        with fixture.data().connection() as conn:
            conn.execute(
                "CREATE TRIGGER reject_role_grant BEFORE INSERT ON translator_project_access BEGIN SELECT RAISE(ABORT, 'synthetic grant failure'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.admin.put(self.url, json={"roles": ["editor"]})
        self.assertEqual(self.state(), (False, []))
        with fixture.data().connection() as conn:
            conn.execute("DROP TRIGGER reject_role_grant")
        self.runtime.projects.assign(1, self.identity, 2, roles=["editor"])
        with fixture.data().connection() as conn:
            conn.execute(
                "CREATE TRIGGER reject_role_remove BEFORE DELETE ON translator_user_project_roles BEGIN SELECT RAISE(ABORT, 'synthetic role failure'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.admin.put(self.url, json={"roles": []})
        self.assertEqual(self.state(), (True, ["editor"]))

    def test_legacy_role_endpoints_are_removed(self):
        routes = {rule.rule for rule in self.app.url_map.iter_rules()}
        self.assertNotIn("/editor/<folder>/api/user_roles/<int:user_id>", routes)
        self.assertNotIn("/admin/users/<int:uid>/roles", routes)
        for path in ("/editor/Fixture/api/user_roles/2", "/admin/users/2/roles"):
            self.assertEqual(
                self.admin.post(path, json={"roles": ["editor"]}).status_code, 404
            )
        self.assertEqual(self.state(), (False, []))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
