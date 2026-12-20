"""Plugin dispatch shared by dialogue suggestions, previews and durable jobs."""

from copy import deepcopy
from scriptneko.domain.translation import parse_response
from scriptneko.services.projects import ProjectError
from scriptneko.sdk import PluginError


def execute_translation(manager, request, batch, engine, config, *, on_response=None):
    payload = {
        "user_id": request.actor_id,
        "project_id": request.project_id,
        "file_key": request.file_key,
        "surface": request.surface,
        "provider": engine,
        "batch": batch,
        "batch_id": request.batch_id,
        "source_locale": request.source_locale,
        "target_locale": request.target_locale,
    }
    manager.emit("translation.before", payload, config)
    response = manager.generate(engine, request, config)
    if on_response is not None:
        try:
            # Durable jobs retain the exact SDK message before parsing. A
            # malformed response is still useful evidence of a billed call.
            on_response(response)
        except Exception as exc:
            # The provider has returned, but its response is not durably known.
            # A storage failure must never become an automatic paid retry.
            raise PluginError("Provider response could not be saved; review before retrying.",
                              code="uncertain", uncertain=True) from exc
    translations = parse_response(response.text, batch)
    manager.emit("translation.after", {**payload, "translations": translations}, config)
    return translations


class TranslationProvider:
    def __init__(self, manager, config):
        self.manager, self.config = manager, config

    def settings(self):
        return deepcopy(self.config.get_all())

    def choose(self, requested, project_default, settings):
        selected = (
            requested or project_default or self.manager.default_provider(settings)
        )
        self.check(selected, settings)
        return selected

    def check(self, selected, settings):
        available = {item["id"] for item in self.manager.providers(settings)}
        current = {item["id"] for item in self.manager.providers()}
        if selected not in available or selected not in current:
            raise ProjectError("invalid", "Select an enabled translation provider")

    def translate(self, request, batch, engine, settings):
        self.check(engine, settings)
        return execute_translation(self.manager, request, batch, engine, settings)
