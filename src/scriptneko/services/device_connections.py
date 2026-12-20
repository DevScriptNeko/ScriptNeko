"""Browser-authorized pairing and native launch, independent of HTTP/process APIs."""
from .edits import EditError


class DeviceConnections:
    def __init__(self, work, credentials, launch, hook_source, base_url, expires_in, *, localization, luna=None):
        self.work, self.credentials, self.launch = work, credentials, launch
        self.hook_source, self.base_url, self.expires_in = hook_source, base_url, expires_in
        self.localization = localization
        self.luna = luna

    def luna_status(self, actor, project_id):
        project = self.project(actor, project_id)
        if self.luna is None:
            raise EditError('unavailable', 'Local Luna setup is unavailable')
        return self.luna.status(actor.user_id, project.id)

    def luna_select(self, actor, project_id):
        project = self.project(actor, project_id)
        if self.luna is None:
            raise EditError('unavailable', 'Local Luna setup is unavailable')
        return self.luna.select(actor.user_id, project.id)

    def project(self, actor, project_id):
        if type(actor.user_id) is not int or not 0 < actor.user_id < 2**63:
            raise EditError('forbidden', 'Sign in to connect a local device')
        with self.work() as work:
            user = work.projects.user(actor.user_id)
            project = work.projects.get(project_id)
            if not project:
                raise EditError('not_found', 'Project not found')
            if not user or not user['is_active'] or (user['role'] != 'admin' and not work.projects.has_access(actor.user_id, project.id)):
                raise EditError('forbidden', 'Current project membership required')
            return project

    def pair(self, actor, project_id, values):
        if not isinstance(values, dict) or set(values) != {'scope'} or values['scope'] not in ('hook', 'native', 'luna-launch'):
            raise EditError('invalid', 'Exactly one scope required: hook, native or luna-launch')
        project = self.project(actor, project_id)
        token = self.credentials.issue(actor.user_id, project.id, values['scope'])
        result = dict(success=True, token=token, expires_in=self.expires_in)
        if values['scope'] == 'hook':
            result['hook_client'] = self.hook_source(self.base_url(), project.id, token)
        return result

    def revoke(self, actor, project_id):
        project = self.project(actor, project_id)
        self.credentials.revoke(actor.user_id, project.id)
        return dict(success=True)

    def luna_launch_intent(self, actor, project_id, values):
        if (not isinstance(values, dict) or set(values) != {'token'}
                or not isinstance(values['token'], str) or not 16 <= len(values['token']) <= 8192):
            raise EditError('invalid', 'Exactly one launcher credential required')
        project = self.project(actor, project_id)
        user = self.credentials.validate(values['token'], project.id, 'luna-launch')
        if not user or user['id'] != actor.user_id:
            raise EditError('forbidden', 'Current local launcher credential required')
        # This receipt authorizes browser connection intent only. It never
        # starts a process or returns private executable paths.
        return dict(success=True)

    def start(self, actor, project_id, values, *, hidden=False):
        if not isinstance(values, dict) or set(values) != {'language'} or not isinstance(values['language'], str):
            raise EditError('invalid', 'Exactly one UI language required')
        language = values['language']
        if language not in {item['language'] for item in self.localization.snapshot()['languages']}:
            raise EditError('invalid', 'UI language is not installed')
        project = self.project(actor, project_id)
        token = self.credentials.issue(actor.user_id, project.id, 'native')
        if hidden:
            self.launch(project.id, token, language, actor_id=actor.user_id, hidden=True)
        else:
            self.launch(project.id, token, language, actor_id=actor.user_id)
        return dict(success=True)
