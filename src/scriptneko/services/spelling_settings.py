"""Account-wide proofreading preferences; local dictionary capabilities are separate."""
import re
from threading import Lock

from .projects import ProjectError


def validate(values):
    if not isinstance(values, dict) or not values or set(values) - {'enabled', 'language'}:
        raise ProjectError('invalid', 'Expected enabled and/or language')
    if 'enabled' in values and type(values['enabled']) is not bool:
        raise ProjectError('invalid', 'enabled must be boolean')
    if 'language' in values:
        language = values['language']
        if (not isinstance(language, str) or len(language) > 63 or
                (language and not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*', language))):
            raise ProjectError('invalid', 'Expected a language tag or an empty project-language selection')


class SpellingSettings:
    def __init__(self, store, identity, dictionaries, download, *, windows, changed):
        self.store, self.identity = store, identity
        self.dictionaries, self.download, self.windows, self.changed = dictionaries, download, windows, changed
        self.catalog_lock, self.catalog_generation = Lock(), 0
        self.catalog_snapshot = None

    def _account(self, work, credentials):
        return self.identity.authorize_credentials(work.credentials, *credentials)['id']

    def native_snapshot(self, actor_id):
        """Only called after current native credential and project ACL authorization."""
        result = self.store.read(actor_id)
        with self.catalog_lock:
            generation = self.catalog_generation
        return {**result['values'], 'revision': result['revision'], 'dictionaries_generation': generation}

    def _native(self, actor_id, local):
        capability = dict(local=bool(local), available=False, platform='windows' if self.windows else 'other',
                          reason='remote' if not local else 'platform', dictionaries=[])
        if not local or not self.windows:
            return capability
        try:
            items = tuple(self.dictionaries())
        except OSError:
            return {**capability, 'reason': 'unavailable'}
        snapshot = tuple((item.language, item.name) for item in items)
        with self.catalog_lock:
            changed = snapshot != self.catalog_snapshot
            self.catalog_snapshot = snapshot
            if changed:
                self.catalog_generation += 1
        if changed:
            # Windows dictionaries belong to the installation, so every active
            # account must refresh its local checker when their catalog changes.
            self.changed(None)
        return {**capability, 'available': True, 'reason': '',
                'dictionaries': [dict(language=language, name=name) for language, name in snapshot]}

    def read(self, *credentials, local=False):
        with self.identity.work() as work:
            actor_id = self._account(work, credentials)
            result = self.store.read(actor_id)
        return dict(success=True, **result, native=self._native(actor_id, local))

    def update(self, credentials, command, *, local=False):
        # Credential revocation cannot race a preference publication. Dictionary
        # enumeration and event delivery happen after releasing the DB lease.
        with self.identity.work(write=True) as work:
            actor_id = self._account(work, credentials)
            if not isinstance(command, dict) or set(command) != {'revision', 'operation_id', 'values'}:
                raise ProjectError('invalid', 'Expected revision, operation_id and values')
            if not isinstance(command['revision'], str) or not re.fullmatch('[0-9a-f]{64}', command['revision']):
                raise ProjectError('invalid', 'Invalid revision')
            if not isinstance(command['operation_id'], str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}', command['operation_id']):
                raise ProjectError('invalid', 'Invalid operation_id')
            validate(command['values'])
            result = self.store.execute(actor_id, command)
        # Replayed receipts also invalidate: a response/event may have been lost
        # after the durable publication. Clients compare snapshots before work.
        self.changed(actor_id)
        return {**result, 'native': self._native(actor_id, local)}

    def download_dictionaries(self, credentials, *, local=False):
        with self.identity.work() as work:
            self._account(work, credentials)
        if not local:
            raise ProjectError('forbidden', 'Dictionary installation requires a direct local connection')
        if not self.windows:
            raise ProjectError('unavailable', 'Windows spelling dictionaries are unavailable')
        try:
            self.download()
        except OSError as error:
            raise ProjectError('unavailable', 'Could not open Windows language settings') from error
        return dict(success=True)
