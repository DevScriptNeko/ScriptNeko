"""Local browser overlay commands; OS effects never hold a DB transaction."""
from .edits import EditError


class OverlayWindows:
    def __init__(self, work, windows):
        self.work, self.windows = work, windows

    def owner(self, actor, project_id):
        if type(actor.user_id) is not int or not 0 < actor.user_id < 2**63:
            raise EditError('sign_in_required', 'Sign in to control a local window')
        with self.work() as work:
            project = work.projects.get(project_id)
            if not project:
                raise EditError('not_found', 'Project not found')
            user = work.projects.user(actor.user_id)
            if not user or not user['is_active'] or (
                user['role'] != 'admin' and not work.projects.has_access(actor.user_id, project.id)
            ):
                raise EditError('role_forbidden', 'Current project membership required')
        return actor.user_id, actor.guest_key, project_id

    def register(self, actor, project_id, body):
        owner = self.owner(actor, project_id)
        if body != {} or not isinstance(body, dict):
            raise EditError('invalid', 'Empty object required')
        return dict(success=True, **self.windows.register(owner))

    @staticmethod
    def validate(body):
        if not isinstance(body, dict) or not isinstance(body.get('action'), str):
            raise EditError('invalid', 'Window action required')
        action = body['action']
        fields = {'style': {'opacity', 'frameless'}, 'move': {'x', 'y'}, 'close': set(), 'release': set()}
        if action not in fields or set(body) != fields[action] | {'action'}:
            raise EditError('invalid', 'Unsupported action or fields')
        if action == 'style' and (type(body['opacity']) is not int or not 40 <= body['opacity'] <= 100
                                  or type(body['frameless']) is not bool):
            raise EditError('invalid', 'Opacity 40–100 and boolean frameless required')
        if action == 'move' and any(type(body[k]) is not int or not -32768 <= body[k] <= 32767 for k in ('x', 'y')):
            raise EditError('invalid', 'Integer coordinates from -32768 to 32767 required')
        return body

    def command(self, actor, project_id, window_id, body):
        owner = self.owner(actor, project_id)
        body = self.validate(body)
        self.windows.command(owner, window_id, body)
        return dict(success=True, window_id=window_id, **body)
