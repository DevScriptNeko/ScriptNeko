"""One installation capability; only the local launcher can arm first setup."""
import hmac
import secrets
import threading
import time

from .accounts import AccountError


class SetupError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


class InstallationSetup:
    LIFETIME = 30 * 60

    def __init__(self, administrator, languages, *, presets=None, preferences=None, clock=time.monotonic):
        self.administrator, self.languages = administrator, languages
        self.presets = presets or (lambda: [{'id': 'sakura', 'name': 'Sakura', 'swatches': ['#a78bfa', '#111827']}])
        self.preferences = preferences or (lambda uid, language, preset: None)
        self.clock = clock
        self._lock = threading.RLock()
        self._token = None
        self._expires = 0

    def arm(self):
        """Not an HTTP action. A restart can replace an expired, unused link."""
        with self._lock:
            if self.administrator.exists():
                self._token = None
                return None
            self._token = secrets.token_urlsafe(48)
            self._expires = self.clock() + self.LIFETIME
            return self._token

    def require(self, token):
        with self._lock:
            if (not self._token or not isinstance(token, str) or not token.isascii()
                    or len(token) > 128 or not hmac.compare_digest(self._token, token)):
                raise SetupError('setup_link_required', 'Open the setup link printed by the local launcher', 403)
            if self.clock() >= self._expires:
                raise SetupError('setup_link_expired', 'Setup link expired; restart ScriptNeko to get another link', 410)
            if self.administrator.exists():
                self._token = None
                raise SetupError('setup_complete', 'An administrator already exists; sign in normally', 409)

    def options(self, token):
        with self._lock:
            self.require(token)
            return {'languages': self.languages(), 'color_presets': self.presets()}

    def complete(self, token, data):
        with self._lock:
            self.require(token)  # Authenticate before validating or hashing a password.
            fields = {'username', 'password', 'confirm_password', 'language', 'color_preset', 'theme_mode'}
            if not isinstance(data, dict) or set(data) != fields:
                raise SetupError('invalid', 'Expected supported setup fields')
            if data['password'] != data['confirm_password']:
                raise SetupError('password_mismatch', 'Passwords differ')
            languages = {row['language'] for row in self.languages()}
            presets = {row['id'] for row in self.presets()}
            if not isinstance(data['language'], str) or data['language'] not in languages:
                raise SetupError('invalid_language', 'Choose an available interface language')
            if not isinstance(data['color_preset'], str) or data['color_preset'] not in presets:
                raise SetupError('invalid_palette', 'Choose an available color palette')
            if data['theme_mode'] not in ('light', 'dark'):
                raise SetupError('invalid_theme', 'Choose light or dark mode')
            try:
                user_id = self.administrator.create(data['username'], data['password'])
            except AccountError:
                raise
            # Account creation is the permanent commit boundary. A preference
            # store failure must never delete the account or reopen bootstrap.
            self._token = None
            warning = False
            try:
                self.preferences(user_id, data['language'], data['color_preset'])
            except Exception:
                warning = True
            return {'user_id': user_id, 'username': data['username'].strip(),
                    'language': data['language'], 'theme_mode': data['theme_mode'],
                    'preferences_warning': warning}
