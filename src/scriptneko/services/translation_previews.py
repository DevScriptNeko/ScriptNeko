"""One explicit provider call for an unsaved project prompt/language preview."""

import math
import re
from scriptneko.domain.translation import build_request
from scriptneko.languages import LanguagePair
from .accounts import AccountError
from .projects import ProjectError
from .dialogue_translation import Provider


class TranslationPreviews:
    def __init__(self, configuration, provider: Provider, identity):
        self.configuration, self.provider, self.identity = (
            configuration,
            provider,
            identity,
        )

    def authorize(self, uid, stamp, token):
        with self.identity.work() as work:
            user = self.identity.authorize_credentials(
                work.credentials, uid, stamp, token
            )
            if user["role"] != "admin":
                raise AccountError("forbidden", "Administrator required")

    @staticmethod
    def text(value, maximum, *, empty=True):
        if (
            not isinstance(value, str)
            or len(value) > maximum
            or (not empty and not value.strip())
        ):
            raise ProjectError("invalid", "Invalid preview text")
        try:
            value.encode("utf-8")
        except UnicodeError as error:
            raise ProjectError("invalid", "Preview must be valid Unicode") from error
        return value

    def preview(self, uid, stamp, token, project_id, body):
        self.authorize(uid, stamp, token)
        self.configuration.require_modules(uid, project_id, 'translation')
        fields = {
            "request_id",
            "revision",
            "line",
            "prompt",
            "provider",
            "source_locale",
            "target_locale",
            "prompt_mode",
        }
        if not isinstance(body, dict) or set(body) != fields:
            raise ProjectError(
                "invalid",
                "Expected preview identity, revision, line, prompt, provider and language fields",
            )
        for field, pattern in [
            ("request_id", "[A-Za-z0-9_-]{16,128}"),
            ("revision", "[0-9a-f]{64}"),
        ]:
            if not isinstance(body[field], str) or not re.fullmatch(
                pattern, body[field]
            ):
                raise ProjectError("invalid", "Invalid preview " + field)
        line = body["line"]
        if not isinstance(line, dict) or set(line) != {
            "id",
            "text",
            "speaker",
            "gender",
        }:
            raise ProjectError("invalid", "Expected line id, text, speaker and gender")
        source_id = self.text(line["id"], 1024, empty=False)
        source = self.text(line["text"], 10000, empty=False)
        speaker = self.text(
            line["speaker"] if line["speaker"] is not None else "", 1000
        )
        if not isinstance(line["gender"], str) or line["gender"] not in {"M", "F", "N"}:
            raise ProjectError("invalid", "Gender must be M, F or N")
        prompt = self.text(body["prompt"], 1000000)
        requested = self.text(body["provider"], 128)
        if not isinstance(body["prompt_mode"], str) or body["prompt_mode"] not in {
            "default",
            "custom",
        }:
            raise ProjectError("invalid", "Invalid project prompt mode")
        if body["prompt_mode"] == "custom" and not prompt.strip():
            raise ProjectError("invalid", "Custom prompt cannot be empty")
        try:
            for key in ("source_locale", "target_locale"):
                self.text(body[key], 128, empty=False)
            pair = LanguagePair.from_metadata(body)
        except (ValueError, TypeError) as error:
            raise ProjectError("invalid", "Invalid preview language pair") from error
        baseline = self.configuration.read(uid, project_id, admin=True)
        if baseline["revision"] != body["revision"]:
            raise ProjectError(
                "conflict", "Project configuration changed; reload before preview"
            )
        context = self.configuration.read(uid, project_id, admin=True, pair=pair, respect_modules=True)
        settings = self.provider.settings()
        engine = self.provider.choose(requested, baseline["engine"], settings)
        try:
            timeout = float(settings.get("TIMEOUT_SECONDS", 120))
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError()
            settings["TIMEOUT_SECONDS"] = min(timeout, 120)
        except (ValueError, TypeError, OverflowError) as error:
            raise ProjectError(
                "unavailable", "Translation timeout configuration is invalid"
            ) from error
        settings["MAX_RETRIES"] = 0
        draft = context | dict(
            prompt=prompt,
            prompt_mode=body["prompt_mode"],
            source_locale=pair.source,
            target_locale=pair.target,
        )
        # A fixed wire ID avoids interpreting a format-specific sample ID as protocol.
        batch = [("preview_line", line["gender"], source, speaker)]
        request = build_request(
            batch,
            settings,
            "LIVE_TEST",
            body["request_id"],
            draft,
            project_id=project_id,
            language_pair_override=pair,
            actor_id=uid,
        )
        self.authorize(uid, stamp, token)
        self.configuration.require_modules(uid, project_id, 'translation')
        if (
            self.configuration.read(uid, project_id, admin=True)["revision"]
            != baseline["revision"]
        ):
            raise ProjectError(
                "conflict", "Project configuration changed before preview"
            )
        try:
            result = self.provider.translate(request, batch, engine, settings)
            translated = result["preview_line"]
            if (
                not isinstance(translated, str)
                or not translated.strip()
                or len(translated) > 100000
            ):
                raise ValueError()
            translated.encode("utf-8")
        except Exception as error:
            # Even provider-raised ProjectError can contain arbitrary private text.
            raise ProjectError(
                "unavailable",
                "Preview failed or is unconfirmed; another attempt may incur another charge",
            ) from error
        self.authorize(uid, stamp, token)
        self.configuration.require_modules(uid, project_id, 'translation')
        current = self.configuration.read(uid, project_id, admin=True)
        preview_context = self.configuration.read(
            uid, project_id, admin=True, pair=pair, respect_modules=True
        )
        self.provider.check(engine, settings)
        if (
            current["revision"] != baseline["revision"]
            or preview_context["revision"] != context["revision"]
        ):
            raise ProjectError(
                "conflict",
                "Project context changed during preview; discard obsolete result",
            )
        return dict(
            success=True,
            project_id=project_id,
            request_id=body["request_id"],
            configuration_revision=baseline["revision"],
            source_id=source_id,
            provider=engine,
            source_locale=pair.source,
            target_locale=pair.target,
            translation=translated,
        )
