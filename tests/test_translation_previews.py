"""Draft previews against disposable local/team apps and an offline provider."""

from copy import deepcopy
from unittest.mock import patch
import uuid
import test_plugin_app as fixture
from scriptneko.sdk import TranslationResponse
from scriptneko.services.projects import ProjectError


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.url = f"/api/v1/projects/{self.project}/translation-previews"
        self.configuration = f"/api/v1/projects/{self.project}/configuration"
        self.command = dict(
            request_id=uuid.uuid4().hex,
            revision=self.client.get(self.configuration).json["revision"],
            line=dict(
                id="54.660::format-specific",
                text="Hot outside",
                speaker=None,
                gender="N",
            ),
            prompt="Draft instructions",
            provider="deepseek",
            source_locale="EN",
            target_locale="de",
            prompt_mode="custom",
        )

    def test_one_call_draft_context_and_no_project_or_history_writes(self):
        before = self.client.get(self.configuration).json
        with self.runtime.edit_work() as work:
            counts = {
                table: work.connection.execute(
                    "SELECT COUNT(*) FROM " + table
                ).fetchone()[0]
                for table in (
                    "translation_jobs",
                    "translation_attempts",
                    "translator_editor_entries",
                )
            }
        with patch.object(
            self.runtime.plugins,
            "generate",
            return_value=TranslationResponse("preview_line::<literal> Ergebnis"),
        ) as generate:
            response = self.client.post(self.url, json=self.command)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["translation"], "<literal> Ergebnis")
        self.assertEqual(response.json["source_id"], self.command["line"]["id"])
        self.assertEqual(response.json["request_id"], self.command["request_id"])
        self.assertEqual(response.json["configuration_revision"], before["revision"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        generate.assert_called_once()
        request = generate.call_args.args[1]
        self.assertEqual((request.source_locale, request.target_locale), ("en", "de"))
        self.assertIn("PROJECT INSTRUCTIONS:\nDraft instructions", request.system)
        self.assertIn("Translate dialogue from en to de.", request.system)
        self.assertEqual(request.system.count("ID::TRANSLATION"), 1)
        self.assertEqual(request.actor_id, 1)
        self.assertEqual(request.surface, "translator")
        self.assertIn("preview_line::NEUTRAL_CONTEXT::Hot outside", request.user)
        self.assertEqual(self.client.get(self.configuration).json, before)
        with self.runtime.edit_work() as work:
            for table, count in counts.items():
                self.assertEqual(
                    work.connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[
                        0
                    ],
                    count,
                )

    def test_custom_preview_override_preserves_literal_prompt_and_uses_edited_language_pair(self):
        prompt = "\n  My locally edited preview prompt  \n"
        before = self.client.get(self.configuration).json
        with patch.object(self.runtime.plugins, "generate", return_value=TranslationResponse("preview_line::Ergebnis")) as generate:
            response = self.client.post(self.url, json=self.command | {
                "source_locale": "ja", "target_locale": "de", "prompt": prompt})
        self.assertEqual(response.status_code, 200, response.json)
        request = generate.call_args.args[1]
        self.assertIn("PROJECT INSTRUCTIONS:\n" + prompt, request.system)
        self.assertEqual((request.source_locale, request.target_locale), ("ja", "de"))
        self.assertIn("Translate dialogue from ja to de.", request.system)
        self.assertEqual(request.system.count("HOST TRANSLATION CONTRACT"), 1)
        self.assertEqual(request.system.count("ID::TRANSLATION"), 1)
        self.assertEqual(self.client.get(self.configuration).json, before)

    def test_validation_rejects_before_dispatch(self):
        variants = [
            None,
            {},
            self.command | {"folder": "Fixture"},
            self.command | {"request_id": "short"},
            self.command | {"revision": "bad"},
            self.command | {"line": self.command["line"] | {"gender": []}},
            self.command | {"line": self.command["line"] | {"text": " "}},
            self.command | {"line": self.command["line"] | {"text": "x" * 10001}},
            self.command | {"line": self.command["line"] | {"extra": 1}},
            self.command | {"prompt": "\ud800"},
            self.command | {"prompt": ""},
            self.command | {"provider": []},
            self.command | {"source_locale": None},
            self.command | {"target_locale": "../bad"},
            self.command | {"target_locale": "ab-" * 100 + "cd"},
            self.command | {"prompt_mode": []},
        ]
        with patch.object(self.runtime.plugins, "generate") as generate:
            for body in variants:
                response = self.client.post(self.url, json=body)
                self.assertEqual(response.status_code, 400, response.json)
            self.assertEqual(
                self.client.post(self.url + "?x=1", json=self.command).status_code, 400
            )
            self.assertEqual(
                self.client.post(
                    self.url,
                    data="x" * (4 * 1024 * 1024 + 1),
                    content_type="application/json",
                ).status_code,
                413,
            )
            generate.assert_not_called()

    def test_auth_csrf_unknown_project_and_removed_route(self):
        for admin, status in [(None, 401), (False, 403)]:
            client = self.app.test_client()
            if admin is not None:
                fixture.authenticate(client, admin=admin)
            self.assertEqual(
                client.post(self.url, json=self.command).status_code, status
            )
        self.assertEqual(
            self.client.post(
                self.url, json=self.command, headers={"X-CSRF-Token": "wrong"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/projects/missing/translation-previews", json=self.command
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/project/test_translation", json=self.command
            ).status_code,
            404,
        )

    def save_prompt(self, prompt):
        before = self.runtime.project_configuration.read(1, self.project)
        self.runtime.project_configuration.update(1, self.project, {'revision': before['revision'], 'prompt': prompt})

    def test_stale_configuration_does_not_call_provider(self):
        self.save_prompt('New saved prompt')
        with patch.object(self.runtime.plugins, "generate") as generate:
            self.assertEqual(
                self.client.post(self.url, json=self.command).status_code, 409
            )
            generate.assert_not_called()

    def test_changed_context_during_provider_discards_result(self):
        def changed(*args):
            self.save_prompt('Changed')
            return TranslationResponse("preview_line::OBSOLETE")

        with patch.object(self.runtime.plugins, "generate", side_effect=changed):
            response = self.client.post(self.url, json=self.command)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertNotIn("OBSOLETE", response.text)

    def test_changed_preview_pair_glossary_discards_result(self):
        def changed(*args):
            from scriptneko.languages import LanguagePair
            with self.runtime.project_work(write=True) as work:
                project = work.projects.get(self.project)
                self.runtime.glossary.configure(work, project, LanguagePair('en', 'de'), [dict(term='Hot', trans='Warm')])
                work.commit()
            return TranslationResponse("preview_line::OBSOLETE")

        with patch.object(self.runtime.plugins, "generate", side_effect=changed):
            response = self.client.post(self.url, json=self.command)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertNotIn("OBSOLETE", response.text)

    def test_revoked_session_after_dispatch_discards_result(self):
        def revoked(*args):
            with self.runtime.sessions.work(write=True) as work:
                work.connection.execute(
                    "UPDATE browser_sessions SET revoked=1 WHERE user_id=1"
                )
                work.commit()
            return TranslationResponse("preview_line::PRIVATE_RESULT")

        with patch.object(self.runtime.plugins, "generate", side_effect=revoked):
            response = self.client.post(self.url, json=self.command)
        self.assertEqual(response.status_code, 401, response.json)
        self.assertNotIn("PRIVATE_RESULT", response.text)

    def test_provider_errors_and_malformed_output_are_redacted_without_retry(self):
        for error in [
            RuntimeError("PRIVATE_SECRET"),
            ProjectError("invalid", "PRIVATE_SECRET"),
            ValueError("PRIVATE_SECRET"),
        ]:
            with patch.object(
                self.runtime.plugins, "generate", side_effect=error
            ) as generate:
                response = self.client.post(self.url, json=self.command)
            self.assertEqual(response.status_code, 503, response.json)
            self.assertNotIn("PRIVATE_SECRET", response.text)
            generate.assert_called_once()
        for text in [
            "unexpected::PRIVATE",
            "preview_line::",
            "preview_line::a\npreview_line::b",
            "preview_line::" + "x" * 100001,
        ]:
            with patch.object(
                self.runtime.plugins, "generate", return_value=TranslationResponse(text)
            ) as generate:
                self.assertEqual(
                    self.client.post(self.url, json=self.command).status_code, 503
                )
                generate.assert_called_once()

    def test_timeout_cap_no_retry_and_explicit_repetition_is_a_new_call(self):
        provider = self.runtime.translation_previews.provider
        settings = provider.settings() | {"TIMEOUT_SECONDS": 999, "MAX_RETRIES": 9}
        with (
            patch.object(provider, "settings", return_value=deepcopy(settings)),
            patch.object(
                self.runtime.plugins,
                "generate",
                return_value=TranslationResponse("preview_line::Result"),
            ) as generate,
        ):
            for _ in range(2):
                self.assertEqual(
                    self.client.post(self.url, json=self.command).status_code, 200
                )
            self.assertEqual(generate.call_count, 2)
            self.assertEqual(generate.call_args.args[2]["TIMEOUT_SECONDS"], 120)
            self.assertEqual(generate.call_args.args[2]["MAX_RETRIES"], 0)
        with (
            patch.object(
                provider,
                "settings",
                return_value=settings | {"TIMEOUT_SECONDS": float("nan")},
            ),
            patch.object(self.runtime.plugins, "generate") as generate,
        ):
            self.assertEqual(
                self.client.post(self.url, json=self.command).status_code, 503
            )
            generate.assert_not_called()

    def test_disabled_provider_does_not_call(self):
        with patch.object(self.runtime.plugins, "generate") as generate:
            response = self.client.post(
                self.url, json=self.command | {"provider": "missing-provider"}
            )
        self.assertEqual(response.status_code, 400, response.json)
        generate.assert_not_called()

    def test_schema_accepts_actual_command_and_response(self):
        import json
        from jsonschema import Draft202012Validator

        schema = json.loads(
            (fixture.ROOT / "schemas/translation-previews.openapi.json").read_text()
        )
        Draft202012Validator.check_schema(schema)
        with patch.object(
            self.runtime.plugins,
            "generate",
            return_value=TranslationResponse("preview_line::Result"),
        ):
            response = self.client.post(self.url, json=self.command)
        self.assertEqual(response.status_code, 200, response.json)
        for name, value in [
            ("PreviewCommand", self.command),
            ("Preview", response.json),
        ]:
            Draft202012Validator(schema["components"]["schemas"][name]).validate(value)

    def test_removed_admin_role_during_dispatch_discards_result(self):
        def revoked(*args):
            with fixture.data().connection() as conn:
                conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            return TranslationResponse("preview_line::PRIVATE_RESULT")

        with patch.object(self.runtime.plugins, "generate", side_effect=revoked):
            response = self.client.post(self.url, json=self.command)
        self.assertIn(response.status_code, (401, 403), response.json)
        self.assertNotIn("PRIVATE_RESULT", response.text)


class LocalPreviewTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamPreviewTests(Scenarios, fixture.AppTestCase):
    profile = "team"
