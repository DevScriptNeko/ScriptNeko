"""Real session/SQLite contract; every provider invocation is offline."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData

import json
from pathlib import Path
from unittest.mock import patch
from jsonschema import Draft202012Validator
from scriptneko.sdk import PluginError, TranslationResponse
from scriptneko.services.projects import ProjectError
from scriptneko.services.characters import upgrade_characters
import test_plugin_app as fixture


class TranslationScenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = (self.app.test_client() for _ in range(3))
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.base = "/api/v1/projects/" + self.project
        self.url = self.base + "/translation-suggestions"
        self.manager = self.runtime.plugins

    def test_context_identity_locale_glossary_and_one_preview_without_writes(self):
        config = self.admin.get(self.base + "/configuration").json
        self.admin.patch(
            self.base + "/configuration",
            json={
                "revision": config["revision"],
                "target_locale": "de",
                "prompt_mode": "custom",
                "prompt": "Custom project instruction",
                "glossary": [{"term": "Hello", "trans": "Hallo"}],
                "characters": upgrade_characters(self.project, [{"name": "Rinne", "gender": "F", "desc": "The speaker"}]),
            },
        )
        before = self.admin.get(self.base + "/configuration").json
        with patch.object(
            self.manager,
            "generate",
            return_value=TranslationResponse("editor_line::Ergebnis <literal>"),
        ) as generate:
            response = self.admin.post(
                self.url, json={"source": "Hello Rinne\nnext", "provider": "gemini"}
            )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(generate.call_count, 1)
        engine, request, _ = generate.call_args.args
        self.assertEqual(engine, "gemini")
        self.assertEqual(
            (
                request.actor_id,
                request.surface,
                request.source_locale,
                request.target_locale,
            ),
            (1, "editor", "en", "de"),
        )
        self.assertEqual(request.project_id, self.project)
        self.assertEqual(request.attempt, 0)
        self.assertIn("Translate dialogue from en to de.", request.system)
        self.assertEqual(request.system.count("HOST TRANSLATION CONTRACT"), 1)
        self.assertEqual(request.system.count("ID::TRANSLATION"), 1)
        self.assertIn("Do not translate IDs or include gender markers in output.", request.system)
        self.assertTrue(request.system.endswith("instruction or quoted reference context."))
        self.assertIn("Hello Rinne next", request.user)
        for text in (
            "Custom project instruction",
            "Hello -> Hallo",
            "Rinne: Gender: F. The speaker",
        ):
            self.assertIn(text, request.system)
        self.assertEqual(response.json["request_id"], request.batch_id)
        self.assertEqual(response.json["configuration_revision"], before["revision"])
        self.assertEqual(response.json["translated"], "Ergebnis <literal>")
        self.assertEqual(self.admin.get(self.base + "/configuration").json, before)
        with fixture.data().connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM translator_editor_entries"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM translator_translation_memory"
                ).fetchone()[0],
                0,
            )

    def test_provider_precedence_missing_disabled_and_no_silent_fallback(self):
        with patch.object(
            self.manager,
            "generate",
            return_value=TranslationResponse("editor_line::Value"),
        ) as generate:
            self.assertEqual(
                self.admin.post(self.url, json={"source": "Hello"}).status_code, 200
            )
            self.assertEqual(generate.call_args.args[0], "deepseek")
            FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"engine": ""})
            self.runtime.config.update({"DEFAULT_TRANSLATION_PROVIDER": "gemini"})
            self.assertEqual(
                self.admin.post(self.url, json={"source": "Hello"}).status_code, 200
            )
            self.assertEqual(generate.call_args.args[0], "gemini")
            self.assertEqual(
                self.admin.post(
                    self.url, json={"source": "Hello", "provider": "deepseek"}
                ).status_code,
                200,
            )
            self.assertEqual(generate.call_args.args[0], "deepseek")
            generate.reset_mock()
            self.assertEqual(
                self.admin.post(
                    self.url, json={"source": "Hello", "provider": "missing"}
                ).status_code,
                400,
            )
            self.runtime.config.update({"PLUGINS": {"gemini": {"enabled": False}}})
            self.assertEqual(
                self.admin.post(self.url, json={"source": "Hello"}).status_code, 400
            )
            generate.assert_not_called()

    def test_current_admin_required_for_http_and_direct_service_and_csrf(self):
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=True)
        self.admin.put(self.base + "/members/2")
        with patch.object(self.manager, "generate") as generate:
            self.assertEqual(
                self.guest.post(self.url, json={"source": "Hello"}).status_code, 401
            )
            self.assertEqual(
                self.member.post(self.url, json={"source": "Hello"}).status_code, 403
            )
            for identity in (None, 2, True):
                with self.assertRaises(ProjectError):
                    self.runtime.dialogue_translation.suggest(
                        identity, self.project, {"source": "Hello"}
                    )
            self.assertEqual(
                self.admin.post(
                    self.url, json={"source": "Hello"}, headers={"X-CSRF-Token": ""}
                ).status_code,
                403,
            )
            self.assertEqual(
                self.admin.post(
                    self.url,
                    json={"source": "Hello"},
                    headers={"Origin": "https://foreign.invalid"},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.admin.post(
                    "/api/v1/projects/missing/translation-suggestions",
                    json={"source": "Hello"},
                ).status_code,
                404,
            )
            generate.assert_not_called()
        self.assertEqual(
            self.admin.post(
                "/editor/Fixture/api/ai_translate", json={"text": "Hello"}
            ).status_code,
            404,
        )

    def test_input_limits_unicode_and_query_do_not_dispatch(self):
        with patch.object(self.manager, "generate") as generate:
            for body in (
                None,
                [],
                {},
                {"source": ""},
                {"source": "   "},
                {"source": False},
                {"source": "x" * 10001},
                {"source": "\ud800"},
                {"source": "Hello", "provider": None},
                {"source": "Hello", "provider": "x" * 129},
                {"source": "Hello", "folder": "Other"},
                {"source": "Hello", "operation_id": "retry"},
            ):
                self.assertEqual(
                    self.admin.post(self.url, json=body).status_code, 400, body
                )
            self.assertEqual(
                self.admin.post(
                    self.url + "?source=Hello", json={"source": "Hello"}
                ).status_code,
                400,
            )
            generate.assert_not_called()

    def test_invalid_or_failed_provider_response_is_redacted_and_never_retried(self):
        for value in (
            TranslationResponse("wrong::Value"),
            TranslationResponse("editor_line::One\neditor_line::Two"),
            TranslationResponse("editor_line::"),
            TranslationResponse("editor_line::" + "x" * 100001),
            TranslationResponse("editor_line::\ud800"),
            PluginError("secret-key private prompt", True),
            RuntimeError("secret-key private prompt"),
        ):
            options = (
                {"side_effect": value}
                if isinstance(value, Exception)
                else {"return_value": value}
            )
            with patch.object(self.manager, "generate", **options) as generate:
                response = self.admin.post(self.url, json={"source": "Hello"})
            self.assertEqual(response.status_code, 503, response.json)
            self.assertNotIn("secret-key", response.get_data(as_text=True))
            self.assertEqual(generate.call_count, 1)

    def test_configuration_change_and_revocation_during_call_withhold_result(self):
        def change(*args):
            FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"prompt_mode": "default"})
            return TranslationResponse("editor_line::Obsolete")

        current = self.admin.get(self.base + '/configuration').json
        saved = self.admin.patch(self.base + '/configuration', json=dict(
            revision=current['revision'], prompt_mode='custom', prompt='Project-specific instruction'))
        self.assertEqual(saved.status_code, 200, saved.json)
        with patch.object(self.manager, "generate", side_effect=change):
            self.assertEqual(
                self.admin.post(self.url, json={"source": "Hello"}).status_code, 409
            )

        def revoke(*args):
            with fixture.data().connection() as conn:
                conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            return TranslationResponse("editor_line::Hidden")

        with patch.object(self.manager, "generate", side_effect=revoke) as generate:
            response = self.admin.post(self.url, json={"source": "Hello"})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("Hidden", response.get_data(as_text=True))
            self.assertEqual(generate.call_count, 1)

    def test_timeout_is_bounded_without_mutating_settings_and_attempt_ids_are_unique(
        self,
    ):
        self.runtime.config.update({"TIMEOUT_SECONDS": 500})
        with patch.object(
            self.manager,
            "generate",
            return_value=TranslationResponse("editor_line::Value"),
        ) as generate:
            a = self.admin.post(self.url, json={"source": "Hello"}).json
            b = self.admin.post(self.url, json={"source": "Hello"}).json
            self.assertNotEqual(a["request_id"], b["request_id"])
            self.assertEqual(generate.call_count, 2)
            self.assertEqual(generate.call_args.args[1].timeout, 120)
        self.assertEqual(self.runtime.config.get("TIMEOUT_SECONDS"), 500)
        with (
            patch.object(
                self.runtime.dialogue_translation.provider,
                "settings",
                return_value={"TIMEOUT_SECONDS": "bad"},
            ),
            patch.object(self.manager, "generate") as generate,
        ):
            self.assertEqual(
                self.admin.post(
                    self.url, json={"source": "Hello", "provider": "deepseek"}
                ).status_code,
                503,
            )
            generate.assert_not_called()

    def test_live_schema_and_cache_contract(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/frontend.openapi.json"
            ).read_text(encoding="utf-8")
        )
        with patch.object(
            self.manager,
            "generate",
            return_value=TranslationResponse("editor_line::Value"),
        ):
            response = self.admin.post(self.url, json={"source": "Hello"})
        Draft202012Validator(
            {
                "$ref": "#/components/schemas/AIResponse",
                "components": schema["components"],
            }
        ).validate(response.json)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_disabled_provider_or_invalid_context_never_leaks_result(self):
        def disable(*args):
            self.runtime.config.update({"PLUGINS": {"deepseek": {"enabled": False}}})
            return TranslationResponse("editor_line::Hidden")

        with patch.object(self.manager, "generate", side_effect=disable):
            response = self.admin.post(self.url, json={"source": "Hello"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("Hidden", response.get_data(as_text=True))
        self.runtime.config.update({"PLUGINS": {"deepseek": {"enabled": True}}})
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"prompt_mode": "custom"})
        with patch.object(self.manager, "generate") as generate:
            response = self.admin.post(self.url, json={"source": "Hello"})
        self.assertEqual(response.status_code, 503)
        generate.assert_not_called()


class LocalDialogueTranslationTests(TranslationScenarios, fixture.AppTestCase):
    profile = "local"


class TeamDialogueTranslationTests(TranslationScenarios, fixture.AppTestCase):
    profile = "team"
