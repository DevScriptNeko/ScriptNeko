"""One explicit, admin-authorized provider attempt; never an entry writer."""

import math
from typing import Protocol
from uuid import uuid4

from scriptneko.domain.translation import build_request
from scriptneko.sdk import TranslationRequest
from .projects import ProjectError


class Provider(Protocol):
    def settings(self) -> dict: ...
    def choose(self, requested: str, project_default: str, settings: dict) -> str: ...
    def check(self, selected: str, settings: dict) -> None: ...
    def translate(
        self, request: TranslationRequest, batch: list, engine: str, settings: dict
    ) -> dict: ...


class DialogueTranslation:
    def __init__(self, configuration, provider: Provider):
        self.configuration, self.provider = configuration, provider

    def suggest(self, actor_id, project_id, body):
        if not isinstance(body, dict) or set(body) - {"source", "provider", "speaker"}:
            raise ProjectError("invalid", "Expected source and optional provider and speaker")
        source, requested = body.get("source"), body.get("provider", "")
        speaker = body.get("speaker")
        if (
            not isinstance(source, str)
            or not source.strip()
            or len(source) > 10000
            or not isinstance(requested, str)
            or len(requested) > 128
            or (speaker is not None and (not isinstance(speaker, str) or len(speaker) > 1000))
        ):
            raise ProjectError(
                "invalid", "Source requires 1–10000 characters; provider must be an ID"
            )
        try:
            source.encode("utf-8")
            requested.encode("utf-8")
            if speaker is not None:
                speaker.encode("utf-8")
        except UnicodeError as error:
            raise ProjectError(
                "invalid", "Source and provider must be Unicode"
            ) from error
        # This read authorizes and freezes project context in one transaction.
        self.configuration.require_modules(actor_id, project_id, 'translation', 'dialogues')
        context = self.configuration.read(actor_id, project_id, admin=True, respect_modules=True)
        settings = self.provider.settings()
        engine = self.provider.choose(requested, context["engine"], settings)
        try:
            timeout = float(settings.get("TIMEOUT_SECONDS", 120))
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError("Invalid timeout")
            settings["TIMEOUT_SECONDS"] = min(timeout, 120)
        except (ValueError, TypeError, OverflowError) as error:
            raise ProjectError(
                "unavailable", "Translation timeout configuration is invalid"
            ) from error
        batch = [("editor_line", "N", source.strip(), speaker)]
        request_id = uuid4().hex
        try:
            request = build_request(
                batch,
                settings,
                "EDITOR_AI",
                request_id,
                context,
                project_id=project_id,
                surface="editor",
                actor_id=actor_id,
            )
        except (ValueError, KeyError, TypeError) as error:
            raise ProjectError(
                "unavailable", "Project translation context is invalid"
            ) from error
        try:
            result = self.provider.translate(request, batch, engine, settings)
            translated = result["editor_line"]
            if (
                not isinstance(translated, str)
                or not translated.strip()
                or len(translated) > 100000
            ):
                raise ValueError("Invalid provider output")
            translated.encode("utf-8")
        except ProjectError:
            raise
        except Exception as error:
            # Provider error text can contain credentials, prompts or response bodies.
            raise ProjectError(
                "unavailable",
                "Translation provider failed; retrying may incur another charge",
            ) from error
        # No SQLite transaction spans the external call. Revoked accounts and changed
        # project settings must not receive an obsolete result after it completes.
        current = self.configuration.read(actor_id, project_id, admin=True, respect_modules=True)
        self.configuration.require_modules(actor_id, project_id, 'translation', 'dialogues')
        self.provider.check(engine, settings)
        if current["revision"] != context["revision"]:
            raise ProjectError(
                "conflict", "Project configuration changed during translation"
            )
        return dict(
            success=True,
            project_id=project_id,
            provider=engine,
            source_locale=context["source_locale"],
            target_locale=context["target_locale"],
            configuration_revision=context["revision"],
            request_id=request_id,
            translated=translated,
        )
