"""Session-authorized plugin actions with explicit global/project scopes."""
import json
import re
from typing import Protocol
from .projects import ProjectError


class PluginActionsPort(Protocol):
    def catalog(self) -> dict: ...
    def declaration(self, plugin_id, action) -> dict: ...
    def operation(self, plugin_id, actor_id, project): ...
    def invoke(self, context, plugin_id, action, user, project, payload): ...


class PluginActions:
    def __init__(self, port: PluginActionsPort, work, authorize_credentials):
        self.port, self.work, self.authorize_credentials = port, work, authorize_credentials

    def _authority(self, identity, project_id=None, access='member'):
        with self.work() as work:
            user = self.authorize_credentials(work.credentials, *identity)
            if access == 'admin' and user['role'] != 'admin':
                raise ProjectError('forbidden', 'Administrator required')
            project = None
            if project_id is not None:
                if not isinstance(project_id, str) or not re.fullmatch('[0-9a-f]{32}', project_id):
                    raise ProjectError('invalid', 'Project ID required')
                project = work.projects.get(project_id)
                if not project:
                    raise ProjectError('not_found', 'Project not found')
                if user['role'] != 'admin' and not work.projects.has_access(user['id'], project.id):
                    raise ProjectError('forbidden', 'Project membership required')
            return user, project

    def catalog(self, identity):
        self._authority(identity)
        result = self.port.catalog()
        self._authority(identity)
        return result

    def run(self, identity, plugin_id, action, body, project_id=None):
        user, project = self._authority(identity, project_id)
        declaration = self.port.declaration(plugin_id, action)
        if (declaration.get('scope', 'project') == 'project') != (project_id is not None):
            raise ProjectError('invalid', 'Action scope does not match the URL')
        user, project = self._authority(identity, project_id, declaration['access'])
        if not isinstance(body, dict) or set(body) != {'payload'} or not isinstance(body['payload'], dict):
            raise ProjectError('invalid', 'Expected an object payload; project identity belongs in the URL')
        try:
            if len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 1024 * 1024:
                raise ProjectError('too_large', 'Action payload exceeds 1 MiB')
        except (ValueError, TypeError, UnicodeError) as error:
            if isinstance(error, ProjectError):
                raise
            raise ProjectError('invalid', 'Expected finite JSON and valid Unicode') from error
        # Load/start and arbitrary callbacks run outside DB transactions. Recheck
        # credentials and ACL after startup, immediately before invoking the action.
        with self.port.operation(plugin_id, user['id'], project) as context:
            user, project = self._authority(identity, project_id, declaration['access'])
            return self.port.invoke(context, plugin_id, action, user, project, body['payload'])
