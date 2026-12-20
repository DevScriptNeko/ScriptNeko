"""Project use cases. No Flask, SQLite or implicit current-user dependency."""
from dataclasses import dataclass
from contextlib import AbstractContextManager, nullcontext
from typing import Callable, Protocol
from scriptneko.settings import ProjectSettings
from scriptneko.languages import LanguagePair
from scriptneko.text import unicode_text
from scriptneko.domain.project_roles import PROJECT_ROLES
from scriptneko.domain.project_intake import source_import_summary


class ProjectError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Project:
    id: str
    folder: str
    metadata: dict
    cover: dict | None = None

    def public(self):
        # Never serialize the settings object (it includes guest credentials).
        return {'id': self.id, 'folder': self.folder,
                'name': self.metadata.get('name') or self.folder,
                'status': self.metadata.get('status', 'active'),
                'engine': self.metadata.get('engine', ''),
                'download_allow_user': self.metadata.get('download_allow_user', True),
                'source_locale': self.metadata.get('source_locale', 'en'),
                'target_locale': self.metadata.get('target_locale', 'pl'),
                'prompt_mode': self.metadata.get('prompt_mode', 'default'),
                'templates': list(self.metadata['templates']),
                'cover': self.cover, **source_import_summary(self.metadata)}


class ProjectRepository(Protocol):
    def user(self, user_id: int) -> dict | None: ...
    def get(self, identity: str) -> Project | None: ...
    def at_location(self, folder: str) -> Project | None: ...
    def list(self, user_id: int | None, limit: int, offset: int) -> tuple[list[Project], int]: ...
    def has_access(self, user_id: int, project_id: str) -> bool: ...
    def has_entries(self, project_id: str) -> bool: ...
    def create(self, metadata: dict) -> Project: ...
    def patch(self, identity: str, values: dict, remove: tuple = ()) -> Project: ...
    def members(self, project_id: str) -> list[dict]: ...
    def grant(self, project_id: str, user_id: int, granted_by: int) -> None: ...
    def revoke(self, project_id: str, user_id: int) -> None: ...
    def roles(self, project_id: str, user_id: int) -> list[str]: ...
    def set_roles(self, project_id: str, user_id: int, roles: list[str]) -> None: ...
    def ai_chat_member(self, project_id: str, user_id: int) -> dict | None: ...
    def ai_chat_operation(self, actor_id: int, operation_id: str) -> dict | None: ...
    def ai_chat_update(self, project_id: str, user_id: int, enabled: bool, limits: dict) -> None: ...
    def ai_chat_record(self, actor_id: int, operation_id: str, project_id: str, user_id: int, fingerprint: str, result: dict) -> None: ...
    def has_unfinished_jobs(self, project_id: str) -> bool: ...
    def retire(self, project: Project) -> None: ...
    def retirement_state(self, identity: str) -> dict | None: ...


class ProjectWork(Protocol):
    projects: ProjectRepository
    def __enter__(self) -> 'ProjectWork': ...
    def __exit__(self, *args): ...
    def commit(self) -> None: ...


class RetirementStorage(Protocol):
    """A boundary outliving the DB transaction, including ambiguous commits."""
    def operation(self, project_id: str) -> AbstractContextManager: ...
    def stage(self, project: Project) -> None: ...


class CreationAttempt(Protocol):
    def prepare(self, project: Project) -> None: ...


class CreationStorage(Protocol):
    def operation(self) -> AbstractContextManager[CreationAttempt]: ...


def validate_recipe_assignments(metadata):
    """Current project contract; historical conversion belongs to migration V21."""
    if 'template' in metadata:
        raise ProjectError('invalid', 'Use templates; template is not a project field')
    names = metadata.get('templates')
    if (not isinstance(names, list)
            or any(not unicode_text(name) or not name.strip() or name != name.strip()
                   for name in names)
            or len(set(names)) != len(names)):
        raise ProjectError('invalid', 'Templates must be an array of unique, nonempty recipe names without surrounding whitespace')


def validate_metadata(metadata):
    validate_recipe_assignments(metadata)
    try:
        ProjectSettings.parse(metadata)
        LanguagePair.from_metadata(metadata)
    except (ValueError, TypeError) as exc:
        raise ProjectError('invalid', str(exc)) from exc
    if not isinstance(metadata.get('status', 'active'), str) or metadata.get('status', 'active') not in {'active', 'paused', 'draft'}:
        raise ProjectError('invalid', 'Status must be active, paused or draft')
    if not unicode_text(metadata.get('name')) or not metadata['name'].strip() or len(metadata['name']) > 200:
        raise ProjectError('invalid', 'Name must contain 1–200 characters')
    if not unicode_text(metadata.get('engine', '')):
        raise ProjectError('invalid', 'Engine must be a provider ID')
    if 'prompt_preset' in metadata:
        raise ProjectError('invalid', 'Retired project prompt field')
    if metadata.get('prompt_mode', 'default') not in ('default', 'custom'):
        raise ProjectError('invalid', 'Unknown project prompt mode')



class ProjectsService:
    def __init__(self, unit_of_work: Callable[..., ProjectWork], creation_storage: CreationStorage | None = None,
                 retirement_storage: RetirementStorage | None = None, *, invalidate_project=None):
        self.unit_of_work = unit_of_work
        self.creation_storage = creation_storage
        self.retirement_storage = retirement_storage
        self.invalidate_project = invalidate_project

    def retire(self, actor_id, identity, *, delete_folder):
        if type(delete_folder) is not bool:
            raise ProjectError('invalid', 'delete_folder must be a boolean')
        # Authorize before entering the storage boundary; the writer transaction
        # rechecks account, project and jobs before any filesystem mutation.
        with self.unit_of_work() as work:
            self._project(work.projects, actor_id, identity, admin=True)
        boundary = self.retirement_storage.operation(identity) if self.retirement_storage else nullcontext()
        with boundary:
            with self.unit_of_work(write=True) as work:
                project = self._project(work.projects, actor_id, identity, admin=True)
                if work.projects.has_unfinished_jobs(project.id):
                    raise ProjectError('conflict', 'Finish or cancel translation jobs before deleting the project')
                if delete_folder:
                    if self.retirement_storage is None:
                        raise ProjectError('unavailable', 'Project storage removal unavailable')
                    self.retirement_storage.stage(project)
                work.projects.retire(project)
                work.commit()
        if self.invalidate_project:
            self.invalidate_project(project.id)

    @staticmethod
    def _actor(repo, actor_id, *, admin=False):
        user = repo.user(actor_id) if type(actor_id) is int else None
        if not user or not user['is_active']:
            raise ProjectError('unauthenticated', 'Active account required')
        if admin and user['role'] != 'admin':
            raise ProjectError('forbidden', 'Administrator required')
        return user

    @staticmethod
    def _project(repo, actor_id, identity, *, admin=False):
        actor = ProjectsService._actor(repo, actor_id, admin=admin)
        project = repo.get(identity)
        if not project or (actor['role'] != 'admin' and not repo.has_access(actor_id, project.id)):
            raise ProjectError('not_found', 'Project not found')
        return project

    def list(self, actor_id, *, limit=50, offset=0):
        if type(limit) is not int or type(offset) is not int or not 1 <= limit <= 100 or not 0 <= offset <= 2147483647:
            raise ProjectError('invalid', 'limit must be 1–100 and offset must be 0–2147483647')
        with self.unit_of_work() as work:
            actor = self._actor(work.projects, actor_id)
            rows, total = work.projects.list(None if actor['role'] == 'admin' else actor_id, limit, offset)
            return {'items': [p.public() for p in rows], 'total': total, 'limit': limit, 'offset': offset}

    def get(self, actor_id, identity):
        with self.unit_of_work() as work:
            return self._project(work.projects, actor_id, identity).public()

    def create(self, actor_id, metadata):
        metadata = {'source_locale':'en', 'target_locale':'pl', 'prompt_mode':'default', 'templates': []} | metadata
        # No recovery/storage access before authorization. The writer rechecks
        # authority, while the storage boundary outlives an ambiguous commit.
        with self.unit_of_work() as work:
            self._actor(work.projects, actor_id, admin=True)
        validate_metadata(metadata)
        if metadata['prompt_mode'] != 'default':
            raise ProjectError('invalid', 'Create the project first, then save custom instructions through configuration')
        pair = LanguagePair.from_metadata(metadata)
        metadata = metadata | {'source_locale': pair.source, 'target_locale': pair.target}
        boundary = self.creation_storage.operation() if self.creation_storage else nullcontext()
        with boundary as creation:
            with self.unit_of_work(write=True) as work:
                self._actor(work.projects, actor_id, admin=True)
                project = work.projects.create(metadata)
                if creation is not None:
                    creation.prepare(project)
                work.commit()
                return project.public()

    def set_status(self, actor_id, identity, status):
        with self.unit_of_work(write=True) as work:
            project = self._project(work.projects, actor_id, identity, admin=True)
            if not isinstance(status, str) or status not in {'active', 'paused', 'draft'}:
                raise ProjectError('invalid', 'Status must be active, paused or draft')
            result = work.projects.patch(project.id, {'status': status})
            work.commit()
            return result.public()

    def set_languages(self, actor_id, identity, values):
        if not isinstance(values, dict) or set(values) - {'source_locale', 'target_locale'}:
            raise ProjectError('invalid', 'Unsupported language setting')
        with self.unit_of_work(write=True) as work:
            project = self._project(work.projects, actor_id, identity, admin=True)
            metadata = project.metadata | values
            validate_metadata(metadata)
            pair = LanguagePair.from_metadata(metadata)
            if pair != LanguagePair.from_metadata(project.metadata) and '_game_assets_import' in project.metadata:
                raise ProjectError('native_language_bound', 'Native game assets belong to this language pair; create a project for a different pair')
            if pair != LanguagePair.from_metadata(project.metadata) and work.projects.has_entries(project.id):
                raise ProjectError('conflict', 'Existing dialogue entries belong to this language pair; create a project for a different pair')
            result = work.projects.patch(project.id, values | {'source_locale':pair.source,'target_locale':pair.target})
            work.commit()
            return result.public()

    def members(self, actor_id, project_id):
        with self.unit_of_work() as work:
            project = self._project(work.projects, actor_id, project_id, admin=True)
            return work.projects.members(project.id)

    def roles(self, actor_id, identity, user_id):
        with self.unit_of_work() as work:
            project = self._project(work.projects, actor_id, identity, admin=True)
            if type(user_id) is not int or user_id < 1:
                raise ProjectError('invalid', 'Positive integer user_id required')
            if not work.projects.user(user_id):
                raise ProjectError('not_found', 'User not found')
            return work.projects.roles(project.id, user_id)

    def set_ai_chat(self, actor_id, identity, user_id, body):
        """AI access belongs to current canonical membership, never to a role alias."""
        from scriptneko.domain.ai_assistant import digest, identity as operation_identity
        from scriptneko.domain.ai_assistant_limits import limits as validate_limits
        from scriptneko.services.edits import EditError
        try:
            if (type(body) is not dict or set(body) != {'operation_id','revision','allow_ai_chat','limits'}
                    or type(body['revision']) is not int or body['revision'] < 0
                    or type(body['allow_ai_chat']) is not bool
                    or type(user_id) is not int or user_id < 1):
                raise ProjectError('invalid', 'Complete assistant member grant and revision required')
            operation_id = operation_identity(body['operation_id'])
            values = validate_limits(body['limits'])
            fingerprint = digest(['member-ai-chat',identity,user_id,body])
        except EditError as error:
            raise ProjectError('invalid',str(error)) from None
        with self.unit_of_work(write=True) as work:
            project = self._project(work.projects,actor_id,identity,admin=True)
            user = work.projects.user(user_id)
            member = work.projects.ai_chat_member(project.id,user_id)
            if not user or not user['is_active'] or member is None:
                raise ProjectError('not_found','Active project member required')
            receipt = work.projects.ai_chat_operation(actor_id,operation_id)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise ProjectError('conflict','Assistant permission operation conflict')
                return receipt['result']
            if member['ai_chat_revision'] != body['revision']:
                raise ProjectError('conflict','Assistant member permissions changed; reload before saving')
            work.projects.ai_chat_update(project.id,user_id,body['allow_ai_chat'],values)
            result = dict(success=True,project_id=project.id,user_id=user_id,
                          **work.projects.ai_chat_member(project.id,user_id))
            work.projects.ai_chat_record(actor_id,operation_id,project.id,user_id,fingerprint,result)
            work.commit()
            return result

    def replace_roles(self, actor_id, identity, user_id, roles):
        if not isinstance(roles, list):
            raise ProjectError('invalid', 'roles must be an array')
        self.assign(actor_id, identity, user_id, remove=not roles, roles=roles)
        return sorted(set(roles))

    def assign(self, actor_id, project_id, user_id, *, remove=False, roles=None):
        with self.unit_of_work(write=True) as work:
            project = self._project(work.projects, actor_id, project_id, admin=True)
            if type(user_id) is not int or user_id < 1:
                raise ProjectError('invalid', 'Positive integer user_id required')
            if roles is not None and (not isinstance(roles, list) or any(not isinstance(r, str) or r not in PROJECT_ROLES for r in roles)):
                raise ProjectError('invalid', 'Invalid project roles')
            user = work.projects.user(user_id)
            if not user or (not remove and not user['is_active']):
                raise ProjectError('not_found', 'Active user not found')
            if remove:
                work.projects.revoke(project.id, user_id)
            else:
                work.projects.grant(project.id, user_id, actor_id)
            if roles is not None:
                work.projects.set_roles(project.id, user_id, roles)
            work.commit()
