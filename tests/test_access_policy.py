"""Authorization regressions against the isolated Flask fixture only."""
from fixture_data import fixture_project_id

from fixture_data import FixtureData

import unittest
from unittest.mock import patch
import test_plugin_app as fixture


class AccessPolicyTests(fixture.AppTestCase):
    def setUp(self):
        self.client = fixture.application.app.test_client()

    def login(self, admin=False):
        fixture.authenticate(self.client, admin=admin)

    def test_browser_denial_keeps_the_http_status_and_api_contract(self):
        self.login()
        navigation = {'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8,application/signed-exchange;v=b3;q=0.9'}
        page = self.client.get('/editor/Fixture/', headers=navigation)
        self.assertEqual(page.status_code, 403)
        self.assertIn(b'v3.accessTitle', page.data)
        for accept in ('*/*', 'application/json', 'text/html;q=0.5,application/json'):
            with self.subTest(accept=accept):
                result = self.client.get('/editor/Fixture/', headers={'Accept': accept})
                self.assertEqual(result.status_code, 403)
                self.assertFalse(result.get_json()['success'])

    def test_missing_page_does_not_replace_api_or_asset_errors(self):
        navigation = {'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8'}
        self.login()
        page = self.client.get('/missing-page-for-test', headers=navigation)
        self.assertEqual(page.status_code, 404)
        self.assertIn(b'v3.pageMissing', page.data)
        for prefix in ('/api/v1/', '/static/', '/.well-known/', '/oauth/', '/mcp/'):
            with self.subTest(prefix=prefix):
                result = self.client.get(prefix + 'missing-for-test', headers=navigation)
                self.assertEqual(result.status_code, 404)
                self.assertNotIn(b'v3.pageMissing', result.data)
        self.assertNotIn(b'v3.pageMissing', self.client.get(
            '/missing-page-for-test', headers={'Accept': 'application/json'}).data)

    def test_public_scripts_are_anonymous_and_private_reads_always_refresh_identity(self):
        from flask import g, session

        self.login(admin=True)
        app = fixture.application.app
        public = '/static/session-client.js'
        private = '/api/v1/projects/' + fixture.project_id() + '/recipe-sources'
        with app.test_client().get(public) as reference:
            self.assertEqual(reference.status_code, 200)
            content, etag = reference.data, reference.headers['ETag']
        with patch.object(fixture.application.sessions, 'current', return_value=None) as current:
            with self.client:
                with self.client.get(public) as response:
                    self.assertEqual((response.status_code, response.data), (200, content))
                    self.assertEqual(response.headers['ETag'], etag)
                    self.assertNotIn('Set-Cookie', response.headers)
                    self.assertNotIn('auth_user', g)
                    self.assertNotIn('user_id', session)
                with self.client.head(public) as response:
                    self.assertEqual((response.status_code, response.data), (200, b''))
                    self.assertNotIn('Set-Cookie', response.headers)
                with self.client.get(public, headers={'If-None-Match': etag}) as response:
                    self.assertEqual(response.status_code, 304)
                    self.assertNotIn('Set-Cookie', response.headers)
                current.assert_not_called()
                self.assertEqual(self.client.get(private).status_code, 401)
                self.assertEqual(self.client.get(private).status_code, 401)
                self.assertEqual(current.call_count, 2)
        self.assertEqual(self.client.get(private).status_code, 200)

    def test_anonymous_legacy_reads_and_mutations_are_denied(self):
        cases = [
            (
                "GET",
                "/api/v1/projects/" + fixture.project_id() + "/recipe-sources/content?source_key=probe.txt",
                None,
            ),
            ("PATCH", "/api/v1/projects/missing/status", {"status": "paused"}),
            ("POST", "/api/v1/projects", {"name": "Other", "folder": "Other"}),
            ("POST", "/api/v1/projects/missing/finalize", {"templates": ["fixture"]}),
        ]
        with patch.object(
            fixture.application.projects, "set_status"
        ) as write:
            for method, url, data in cases:
                with self.subTest(url=url):
                    response = self.client.open(
                        url,
                        method=method,
                        json=data,
                        headers={"Accept": "application/json"},
                    )
                    self.assertEqual(response.status_code, 401)
            write.assert_not_called()

    def test_member_without_project_cannot_read_any_legacy_surface(self):
        self.login()
        cases = [
            ("GET", "/api/v1/projects/" + fixture.project_id() + "/recipe-sources", None),
            (
                "GET",
                "/api/v1/projects/" + fixture.project_id() + "/recipe-sources/content?source_key=probe.txt",
                None,
            ),
            ("POST", "/api/v1/projects/" + fixture.project_id() + "/review-documents", {"source_key":"a.json"}),
            (
                "GET",
                fixture.project_info_url("Fixture").rsplit("/", 1)[0]
                + "/review/glossary",
                None,
            ),
            ("GET", fixture.export_url("Fixture", "output"), None),
            ("GET", "/api/v1/projects/" + fixture.project_id() + "/translation-attempts?file_key=a.json", None),
        ]
        self.assertFalse(fixture.project_member(2, 'Fixture'))
        for method, url, data in cases:
            with self.subTest(url=url):
                self.assertEqual(
                    self.client.open(url, method=method, json=data).status_code,
                    404 if "recipe-sources" in url else 403,
                )

    def test_route_folder_takes_precedence_over_forged_body(self):
        self.login()
        runtime = fixture.application._get_current_object()
        runtime.projects.create(1, {'name': 'Allowed', 'folder': 'Allowed'})
        fixture.data().grant(2, 'Allowed', 1)
        response = self.client.get(
            fixture.project_info_url("Fixture").rsplit("/", 1)[0] + "/review/glossary",
            json={'folder': 'Allowed', 'project': 'Allowed'},
        )
        self.assertEqual(response.status_code, 403)

    def test_authorized_file_list_and_admin_status_still_work(self):
        self.login()
        fixture.data().grant(2, 'Fixture', 1)
        self.assertEqual(self.client.get('/api/v1/projects/' + fixture.project_id() + '/recipe-sources').status_code, 200)
        self.login(admin=True)
        self.assertEqual(
            self.client.patch(
                fixture.project_member_url(self.client, "Fixture", 2).split(
                    "/members/"
                )[0]
                + "/status",
                json={"status": "paused"},
            ).status_code,
            200,
        )
        self.assertEqual(
            fixture.application.templates.get_project(fixture_project_id(fixture.application, "Fixture"))[
                "status"
            ],
            "paused",
        )

    def test_guest_gate_preserved_but_not_legacy_access(self):
        runtime = fixture.application._get_current_object()
        FixtureData(runtime.paths.database).patch_project_metadata(
            "Fixture", {"allow_guest_edit": True, "guest_password_hash": ""}
        )
        self.assertEqual(
            self.client.get(fixture.project_info_url("Fixture")).status_code, 200
        )
        self.assertEqual(
            self.client.get("/api/v1/projects/" + fixture.project_id() + "/recipe-sources").status_code,
            401,
        )
        FixtureData(runtime.paths.database).patch_project_metadata("Fixture", {"guest_password_hash": "locked"})
        self.assertEqual(
            self.client.get(fixture.project_info_url("Fixture")).status_code, 401
        )

    def test_task_and_entry_ids_cannot_escape_route_project(self):
        self.login(admin=True)
        from scriptneko.adapters.persistence.tasks import TasksRepository

        with (
            patch.object(TasksRepository, "get", return_value=None),
            patch.object(TasksRepository, "comments") as read,
        ):
            self.assertEqual(
                self.client.get(
                    fixture.tasks_url("Fixture", 991) + "/comments"
                ).status_code,
                404,
            )
            read.assert_not_called()
        from scriptneko.adapters.persistence.dialogue_discussion import (
            DiscussionRepository,
        )

        with (
            patch.object(
                DiscussionRepository, "entry", return_value={"project_id": "Other"}
            ),
            patch.object(DiscussionRepository, "history") as read,
        ):
            self.assertEqual(
                self.client.get(
                    fixture.discussion_url("Fixture", 991, "history")
                ).status_code,
                404,
            )
            read.assert_not_called()

    def test_status_does_not_leak_unassigned_or_fail_open(self):
        self.login()
        from scriptneko.adapters.persistence.dashboard import DashboardRepository
        import sqlite3

        runtime = fixture.application._get_current_object()
        with patch.object(
            runtime.dashboard,
            "scan",
            return_value={(fixture.project_id(), "secret.json"): {"status": "error"}},
        ):
            data = self.client.get("/api/v1/dashboard").json
            self.assertEqual(data["projects"], {})
            self.assertEqual(data["unassigned"], {})
            self.assertFalse(data["is_processing"])
        with patch.object(
            DashboardRepository,
            "projects",
            side_effect=sqlite3.OperationalError("private database path"),
        ):
            response = self.client.get("/api/v1/dashboard")
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private database path", response.get_data(as_text=True))

    def test_new_editor_route_cannot_inherit_html_project_authority(self):
        from auth import login_required
        app = fixture.application.app
        app.add_url_rule('/editor/<folder>/extension-probe',
                         endpoint='editor.extension_probe',
                         view_func=login_required(lambda folder: 'unexpected access'))
        self.login(admin=True)
        self.assertEqual(self.client.get('/editor/Fixture/extension-probe').status_code, 403)

    def test_editor_context_uses_current_membership_and_project_role_override(self):
        import editor_bp
        runtime = fixture.application._get_current_object()
        self.login()
        self.assertEqual(self.client.get('/editor/Fixture/').status_code, 403)
        fixture.data().seed_global_roles(2, ['translator'])
        fixture.data().grant(2, 'Fixture', 1)
        with patch.object(editor_bp, 'render_template', return_value='editor') as render:
            self.assertEqual(self.client.get('/editor/Fixture/').status_code, 200)
            self.assertEqual(render.call_args.kwargs['user_roles'], ['translator'])
            self.assertTrue(render.call_args.kwargs['local_overlay_allowed'])
            self.assertTrue(render.call_args.kwargs['can_download'])
            runtime.projects.assign(1, fixture.project_id(), 2, roles=['proofreader'])
            self.assertEqual(self.client.get('/editor/Fixture/').status_code, 200)
            self.assertEqual(render.call_args.kwargs['user_roles'], ['proofreader'])
            fixture.data().revoke(2, 'Fixture')
            render.reset_mock()
            self.assertEqual(self.client.get('/editor/Fixture/').status_code, 403)
            render.assert_not_called()
            fixture.set_guest_policy('Fixture', allow_guest_edit=True, download_allow_guest=False)
            self.assertEqual(self.client.get('/editor/Fixture/').status_code, 200)
            self.assertEqual(render.call_args.kwargs['user_roles'], [])
            self.assertFalse(render.call_args.kwargs['local_overlay_allowed'])
            self.assertFalse(render.call_args.kwargs['can_download'])

    def test_registered_routes_have_an_explicit_access_contract(self):
        import access_policy as policy

        classified = (
            policy.PUBLIC
            | policy.SELF
            | policy.ADMIN
            | policy.EDITOR_GATEWAYS
            | policy.EDITOR_STATS
        )
        missing = [
            name
            for name, view in fixture.application.app.view_functions.items()
            if name not in classified and not getattr(view, "_access_policy", None)
        ]
        self.assertEqual(missing, [])

    def test_guest_page_reads_current_policy_without_reloading_recipes(self):
        runtime = fixture.application._get_current_object()
        guest = runtime.app.test_client()
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        with patch.object(runtime.templates, 'load_definitions', side_effect=AssertionError('Unrelated recipe scan')):
            self.assertEqual(guest.get('/editor/Fixture/').status_code, 200)
            fixture.set_guest_policy('Fixture', allow_guest_edit=False)
            response = guest.get('/editor/Fixture/')
            self.assertEqual(response.status_code, 302)
            self.assertIn('/login', response.location)


if __name__ == "__main__":
    unittest.main()
