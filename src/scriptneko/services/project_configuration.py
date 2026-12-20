"""One atomic project configuration, conditional updates and authorized samples."""

import hashlib
import json
from copy import deepcopy
from scriptneko.languages import LanguagePair
from scriptneko.domain.project_intake import source_import_graphics_only
from .projects import ProjectsService, ProjectError, validate_metadata
from .characters import validate_characters

FIELDS = {
    "templates",
    "engine",
    "source_locale",
    "target_locale",
    "prompt_mode",
    "prompt",
    "glossary",
    "characters",
    "story_context",
}


def revision(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def validate_content(value):
    if not isinstance(value["prompt"], str) or len(value["prompt"]) > 1_000_000:
        raise ProjectError("invalid", "Prompt must be text up to 1000000 characters")
    try:
        value['prompt'].encode('utf-8')
    except UnicodeError as error:
        raise ProjectError('invalid', 'Prompt must be Unicode') from error
    story = value.get('story_context', '')
    if not isinstance(story, str) or len(story) > 100000:
        raise ProjectError('invalid', 'Story context must be text up to 100000 characters')
    try:
        story.encode('utf-8')
    except UnicodeError as error:
        raise ProjectError('invalid', 'Story context must be Unicode') from error
    validate_characters(value['characters'])
    for name, fields in (("glossary", {"term", "trans"}),):
        rows = value[name]
        if not isinstance(rows, list) or len(rows) > 10000:
            raise ProjectError("invalid", f"{name} must contain at most 10000 rows")
        for row in rows:
            if (
                not isinstance(row, dict)
                or set(row) != fields
                or any(
                    not isinstance(text, str) or len(text) > 100000
                    for text in row.values()
                )
            ):
                raise ProjectError("invalid", f"Invalid {name} row")
            try:
                for text in row.values():
                    text.encode('utf-8')
            except UnicodeError as error:
                raise ProjectError('invalid', f'{name} must be Unicode') from error
    if value["prompt_mode"] == "custom" and not value["prompt"].strip():
        raise ProjectError("invalid", "Custom project instructions require a nonempty prompt")


def configuration(project):
    value = project.metadata.get('_configuration')
    if (not isinstance(value, dict) or set(value) != {'version', 'prompt', 'characters', 'story_context'}
            or type(value['version']) is not int or value['version'] != 3):
        raise ProjectError('unavailable', 'Project context requires migration review')
    try:
        validate_content(dict(prompt=value['prompt'], characters=value['characters'], story_context=value['story_context'], glossary=[], prompt_mode='default'))
    except ProjectError as error:
        raise ProjectError('unavailable', 'Invalid project context') from error
    return deepcopy(dict(prompt=value['prompt'], characters=value['characters'], story_context=value['story_context']))


def configuration_value(work, project, glossary, pair=None, glossary_state=None):
    """Canonical configuration state, read from one caller-owned transaction."""
    public = project.public()
    value = {
        key: public[key]
        for key in (
            "id", "folder", "templates", "engine", "source_locale",
            "target_locale", "prompt_mode",
        )
    }
    value.update(configuration(project))
    value['context_version'] = work.projects.context_version(project.id)
    state = glossary_state if glossary_state is not None else glossary.state(work, project, pair)
    value['glossary'] = [
        {'term': row['term'], 'trans': row['translation']} for row in state['terms']
    ]
    value['glossary_revision'] = glossary.response(
        project, pair or LanguagePair.from_metadata(project.metadata), state
    )['revision']
    return value


class ProjectConfiguration:
    def __init__(
        self, work, recipes, providers, global_prompt, sample, glossary, *, native_empty_templates=None
    ):
        self.work, self.glossary = work, glossary
        self.recipes, self.providers = recipes, providers
        self.global_prompt, self.find_sample = global_prompt, sample
        self.native_empty_templates = native_empty_templates

    def require_modules(self, actor, identity, *modules):
        from scriptneko.domain.module_access import require_module
        from .edits import EditError
        with self.work() as work:
            project = ProjectsService._project(work.projects, actor, identity)
            try:
                for module in modules:
                    require_module(work.connection, actor, identity, module, metadata=project.metadata)
            except EditError as error:
                raise ProjectError(error.code, str(error)) from None

    def _value(self, work, project, pair=None, glossary_state=None):
        return configuration_value(work, project, self.glossary, pair, glossary_state)

    def _response(self, value):
        return value | {
            "revision": revision(value),
            "default_project_prompt": self.global_prompt(),
        }

    @staticmethod
    def scoped_value(work, project, actor, value):
        from scriptneko.domain.module_access import effective_modules
        modules = effective_modules(work.connection, actor, project.id, metadata=project.metadata)
        if not modules['characters']:
            value.update(characters=[], story_context='')
        if not modules['glossary']:
            value.update(glossary=[], glossary_revision='')
        if not modules['translation']:
            value['prompt'] = ''
        return value, modules

    def read(self, actor, identity, *, admin=False, pair=None, respect_modules=False):
        with self.work() as work:
            project = ProjectsService(self.work)._project(
                work.projects, actor, identity, admin=admin
            )
            value = self._value(work, project, pair)
            user = work.projects.user(actor)
            if respect_modules or user['role'] != 'admin':
                value, modules = self.scoped_value(work, project, actor, value)
                result = self._response(value)
                if not modules['translation']:
                    result['default_project_prompt'] = ''
                return result
            return self._response(value)

    def context(self, project_id, pair=None):
        """Trusted host read for one provider request; not an authorization API."""
        with self.work() as work:
            project = work.projects.get(project_id)
            if not project:
                raise ProjectError("not_found", "Project not found")
            return self.scoped_value(work, project, None, self._value(work, project, pair))[0]

    def update(self, actor, identity, values):
        if (
            not isinstance(values, dict)
            or set(values) - FIELDS - {"revision"}
            or not isinstance(values.get("revision"), str)
            or len(values["revision"]) != 64
            or any(char not in "0123456789abcdef" for char in values["revision"])
        ):
            raise ProjectError(
                "invalid", "Supported configuration fields and revision required"
            )
        with self.work(write=True) as work:
            project = ProjectsService(self.work)._project(
                work.projects, actor, identity, admin=True
            )
            before_state = self.glossary.state(work, project)
            before = self._value(work, project, glossary_state=before_state)
            desired = before | {
                key: value for key, value in values.items() if key in FIELDS
            }
            metadata = project.metadata | {
                key: desired[key]
                for key in FIELDS - {"prompt", "glossary", "characters", "story_context"}
            }
            validate_metadata(metadata)
            pair = LanguagePair.from_metadata(metadata)
            desired.update(source_locale=pair.source, target_locale=pair.target)
            if pair != LanguagePair.from_metadata(
                project.metadata
            ) and '_game_assets_import' in project.metadata:
                raise ProjectError(
                    "native_language_bound", "Native game assets belong to this language pair; create a project for a different pair"
                )
            if pair != LanguagePair.from_metadata(
                project.metadata
            ) and work.projects.has_entries(project.id):
                raise ProjectError(
                    "conflict", "Cannot change languages of imported dialogue entries"
                )
            target_state = (
                before_state
                if pair == LanguagePair.from_metadata(project.metadata)
                else self.glossary.state(work, project, pair)
            )
            if "glossary" not in values and pair != LanguagePair.from_metadata(
                project.metadata
            ):
                desired["glossary"] = [
                    {"term": r["term"], "trans": r["translation"]}
                    for r in target_state["terms"]
                ]
            validate_content(desired)
            names = desired["templates"]
            if (
                (not names and not (source_import_graphics_only(project.metadata)
                                    or self.native_empty_templates and self.native_empty_templates(actor, identity)))
                or len(set(names)) != len(names)
                or any(not self.recipes(name) for name in names)
            ):
                raise ProjectError("invalid", "Select existing, unique recipe names")
            if desired["engine"] and desired["engine"] not in {
                item["id"] for item in self.providers()
            }:
                raise ProjectError("invalid", "Choose an enabled translation plugin")
            if values["revision"] != revision(before):
                if desired == before:
                    return self._response(before)
                raise ProjectError(
                    "conflict", "Configuration changed; reload it before saving again"
                )
            bundle = dict(version=3, prompt=desired['prompt'], characters=deepcopy(desired['characters']), story_context=desired['story_context'])
            old_pair = LanguagePair.from_metadata(project.metadata)
            if old_pair != pair:
                project = self.glossary.configure(
                    work, project, old_pair, before["glossary"], state=before_state
                )
            project = self.glossary.configure(
                work, project, pair, desired["glossary"], state=target_state
            )
            updated = work.projects.patch(
                identity,
                {
                    key: desired[key]
                    for key in FIELDS - {"prompt", "glossary", "characters", "story_context"}
                }
                | {"_configuration": bundle},
            )
            work.commit()
            return self._response(self._value(work, updated))

    def sample(self, actor, identity, target_id=None):
        self.require_modules(actor, identity, 'dialogues')
        if target_id is not None and (
            not isinstance(target_id, str)
            or not target_id.strip()
            or len(target_id) > 512
        ):
            raise ProjectError("invalid", "Invalid sample ID")
        with self.work() as work:
            project = ProjectsService(self.work)._project(
                work.projects, actor, identity
            )
            content, _ = self.scoped_value(work, project, actor, configuration(project))
            return self.find_sample(project.metadata | {'id': project.id}, content["characters"], target_id)
