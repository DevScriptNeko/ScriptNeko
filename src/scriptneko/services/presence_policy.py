"""Current account/project authority shared by commands and realtime delivery."""
from hashlib import sha256
import hmac
import time
from .sessions import digest, valid_session
from .edits import EditError
from .guest_entry import guest_grant_key
from .guest_policy import guest_authority
from scriptneko.domain.module_access import account_modules, effective_modules


class PresencePolicy:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def identity(work, credentials):
        uid = credentials.get('user_id')
        if uid is not None:
            if type(uid) is not int or not 0 < uid < 2**63:
                raise EditError('forbidden', 'Invalid account session')
            token = credentials.get('auth_session')
            stamp = credentials.get('auth_stamp')
            if not isinstance(token,str) or not isinstance(stamp,str) or not stamp.isascii() or not valid_session(
                work.sessions.get(digest(token)), uid, stamp, time.time()
            ):
                raise EditError('forbidden','Account session expired')
            user = work.presence.account(uid)
            if not user or not user['is_active'] or not hmac.compare_digest(
                str(credentials.get('auth_stamp', '')), sha256(user['password_hash'].encode()).hexdigest()
            ):
                raise EditError('forbidden', 'Account session expired')
            return dict(participant_id=f'user:{uid}', user_id=uid, name=user['username'], is_admin=user['role']=='admin')
        token = credentials.get('csrf_token')
        if not isinstance(token, str) or not token:
            raise EditError('forbidden', 'Browser session required')
        key = sha256(token.encode()).hexdigest()
        return dict(participant_id='guest:'+key, user_id=None, name='Guest-'+key[:6], is_admin=False)

    def account(self, credentials):
        with self.work() as work:
            person = self.identity(work, credentials)
            return dict(person, modules=account_modules(work.connection, person['user_id']))

    def chat_account_visible(self, user_id):
        with self.work() as work:
            return account_modules(work.connection, user_id)['chat']

    def project(self, credentials, project_id, *, selection=None, guests=True, chat=False, module=None):
        with self.work() as work:
            person = self.identity(work, credentials)
            project = work.projects.get(project_id)
            if not project:
                raise EditError('not_found', 'Project not found')
            member = person['is_admin'] or (person['user_id'] is not None and work.projects.has_access(person['user_id'], project.id))
            authority = None
            if not member:
                authority = guest_authority(
                    project.id, project.metadata,
                    credentials.get(guest_grant_key(project.id), ''),
                )
                if not guests or chat or not authority:
                    raise EditError('forbidden', 'Project access denied')
            modules = effective_modules(work.connection, person['user_id'], project.id,
                                        metadata=project.metadata)
            required = 'chat' if chat else module
            if required is not None and not modules.get(required, False):
                raise EditError('forbidden', 'Project module is unavailable')
            result = dict(person, project_id=project.id, guest_authority=authority, modules=modules)
            if selection is not None:
                if not modules['dialogues']:
                    raise EditError('forbidden', 'Dialogue module is unavailable')
                selected = work.presence.selection(project.id, selection['document_id'], selection['entry_id'])
                if selected is None:
                    raise EditError('not_found', 'Selection not found in project')
                result.update(selected)
            return result
