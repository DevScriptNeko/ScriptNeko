"""Signed, revocable local-device tokens; canonical project IDs, local-device-v2."""
import hashlib
import secrets
import threading
from uuid import UUID
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from scriptneko.services.edits import EditError

MAX_AGE = 30 * 24 * 3600
SCOPES = frozenset({'hook', 'native', 'luna-launch'})


class DeviceCredentials:
    def __init__(self, config, work, stamp):
        self.config, self.work, self.stamp = config, work, stamp
        self.lock = threading.RLock()

    def generation(self, user_id, project_id):
        key = hashlib.sha256(f'{user_id}:{project_id}'.encode()).hexdigest()
        return key, self.config.get('LOCAL_DEVICE_GENERATIONS', {}).get(key, '')

    def serializer(self):
        return URLSafeTimedSerializer(self.config.get('SECRET_KEY'), salt='local-device-v2')

    def issue(self, user_id, project_id, scope):
        """Internal signing port; browser service must authorize the project first."""
        if scope not in SCOPES:
            raise EditError('invalid', 'Invalid device scope')
        try:
            if not isinstance(project_id, str) or UUID(project_id).hex != project_id:
                raise ValueError
        except (ValueError, AttributeError):
            raise EditError('invalid', 'Canonical project ID required') from None
        with self.work() as work:
            project = work.projects.get(project_id)
            user = work.credentials.get(user_id)
            if not project or not user or (user['role'] != 'admin' and not work.projects.has_access(user_id, project.id)):
                raise EditError('forbidden', 'Current project membership required')
        if not user or not user.get('is_active'):
            raise EditError('forbidden', 'Active account required')
        with self.lock:
            _, generation = self.generation(user_id, project_id)
            return self.serializer().dumps(dict(user_id=user_id, project_id=project_id, scope=scope,
                stamp=self.stamp(user), generation=generation))

    def revoke(self, user_id, project_id):
        with self.lock:
            key, _ = self.generation(user_id, project_id)
            generations = dict(self.config.get('LOCAL_DEVICE_GENERATIONS', {}))
            generations[key] = secrets.token_urlsafe(24)
            try:
                saved = self.config.update({'LOCAL_DEVICE_GENERATIONS': generations})
            except (OSError, ValueError) as error:
                raise EditError('unavailable', 'Could not revoke local credentials') from error
            if not saved:
                raise EditError('unavailable', 'Could not revoke local credentials')

    def validate(self, token, project_id, scope):
        try:
            claims = self.serializer().loads(token, max_age=MAX_AGE)
        except (BadSignature, SignatureExpired):
            return None
        if (not isinstance(claims, dict) or set(claims) != {'user_id', 'project_id', 'scope', 'stamp', 'generation'}
                or scope not in SCOPES or type(claims.get('user_id')) is not int
                or not 0 < claims['user_id'] < 2**63
                or claims.get('project_id') != project_id or claims.get('scope') != scope):
            return None
        with self.work() as work:
            user = work.credentials.get(claims['user_id'])
            if not user or not user.get('is_active') or claims.get('stamp') != self.stamp(user):
                return None
            _, generation = self.generation(user['id'], project_id)
            if claims.get('generation') != generation:
                return None
            project = work.projects.get(project_id)
            if not project or (user['role'] != 'admin' and not work.projects.has_access(user['id'], project.id)):
                return None
        return user
