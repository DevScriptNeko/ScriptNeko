"""Trusted registry operations behind the plugin action service port."""
import copy
from uuid import uuid4
from scriptneko.sdk import ActionContext, Invocation
from scriptneko.sdk.contracts import _invoke
from scriptneko.services.projects import ProjectError


class PluginActionsAdapter:
    def __init__(self, manager):
        self.manager = manager

    def catalog(self):
        data = self.manager.config()
        return dict(providers=[{'id': row['id'], 'name': row['name']} for row in self.manager.providers(data)],
                    default_provider=self.manager.default_provider(data))

    def declaration(self, plugin_id, action):
        record = self.manager.records.get(plugin_id)
        if record and self.manager.enabled(plugin_id):
            declaration = next((row for row in record['manifest'].get('actions', []) if row['id'] == action), None)
            if declaration:
                return copy.deepcopy(declaration)
        raise ProjectError('not_found', 'Plugin action not found')

    def operation(self, plugin_id, actor_id, project):
        return self.manager.operation(plugin_id, invocation=Invocation(project_id=project.id if project else None,
            actor_id=actor_id, request_id=uuid4().hex, surface='action', readonly=False))

    def invoke(self, context, plugin_id, action, user, project, payload):
        action_context = ActionContext(project_id=project.id if project else None, user_id=user['id'],
                                       is_admin=user['role'] == 'admin', server_port=self.manager.server_port())
        return _invoke(context.actions[action], action_context, copy.deepcopy(payload), self.manager.settings(plugin_id))
