"""Conditional host configuration commands, independent of Flask and plugins."""
from contextlib import ExitStack
import json
import re
from typing import Protocol

from .accounts import AccountError
from .projects import ProjectError

DEFAULT = '@default'
MAX_BYTES = 1024 * 1024


class PluginAdministrationPort(Protocol):
    def catalog(self) -> dict: ...
    def profile_catalog(self, query) -> dict: ...
    def profile(self, profile_id) -> dict: ...
    def profile_source(self, profile_id) -> tuple[bytes, str]: ...
    def lock(self, resource, values): ...
    def check(self, resource, actor, command): ...
    def prepare(self, resource, values): ...
    def publish(self, resource, actor, command, prepared): ...
    def finish(self, resource): ...
    def prepare_activation(self, resources, profile): ...
    def publish_activation(self, actor, prepared): ...


def validate(command):
    if not isinstance(command, dict) or set(command) != {'revision', 'operation_id', 'values'}:
        raise ProjectError('invalid', 'Expected revision, operation_id and values')
    for field, pattern in [('revision', '[0-9a-f]{64}'), ('operation_id', '[A-Za-z0-9_-]{16,128}')]:
        if not isinstance(command[field], str) or not re.fullmatch(pattern, command[field]):
            raise ProjectError('invalid', 'Invalid ' + field)
    if not isinstance(command['values'], dict) or not command['values']:
        raise ProjectError('invalid', 'Expected nonempty values')
    try:
        if len(json.dumps(command, ensure_ascii=False, allow_nan=False).encode('utf-8')) > MAX_BYTES:
            raise ProjectError('too_large', 'Plugin settings exceed 1 MiB')
    except (ValueError, TypeError, UnicodeError) as error:
        if isinstance(error, ProjectError):
            raise
        raise ProjectError('invalid', 'Expected finite JSON and valid Unicode') from error


class PluginAdministration:
    def __init__(self, port: PluginAdministrationPort, identity):
        self.port, self.identity = port, identity

    def _authorize(self, work, identity):
        user = self.identity.authorize_credentials(work.credentials, *identity)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def read(self, *identity):
        with self.identity.work() as work:
            self._authorize(work, identity)
        result = self.port.catalog()  # May perform trusted plugin migrations.
        with self.identity.work() as work:
            self._authorize(work, identity)
        return result

    def profiles(self, identity, query):
        """Read declarative inventory without loading any engine or codec."""
        with self.identity.work() as work:
            self._authorize(work, identity)
        if (type(query) is not dict or set(query) != {'q', 'plugin_id', 'state', 'limit', 'offset'}
                or type(query['q']) is not str or len(query['q']) > 200
                or '\x00' in query['q'] or any(0xD800 <= ord(c) <= 0xDFFF for c in query['q'])
                or type(query['plugin_id']) is not str
                or query['plugin_id'] and not re.fullmatch('[a-z][a-z0-9_-]{0,63}', query['plugin_id'])
                or query['state'] not in ('all', 'enabled', 'disabled', 'error')
                or type(query['limit']) is not int or not 1 <= query['limit'] <= 100
                or type(query['offset']) is not int or not 0 <= query['offset'] <= 2147483647):
            raise ProjectError('invalid', 'Invalid game profile catalog query')
        result = self.port.profile_catalog(query)
        with self.identity.work() as work:
            self._authorize(work, identity)
        return result

    def profile(self, identity, profile_id):
        """Only an explicitly opened profile may invoke its trusted engine."""
        with self.identity.work() as work:
            self._authorize(work, identity)
        if type(profile_id) is not str or not re.fullmatch(
                '[a-z][a-z0-9_-]{0,63}:[a-z][a-z0-9_-]{0,63}', profile_id):
            raise ProjectError('invalid', 'Invalid game profile identity')
        result = self.port.profile(profile_id)
        with self.identity.work() as work:
            self._authorize(work, identity)
        return result

    def profile_source(self, identity, profile_id):
        """Authorize a selected declarative download, never configuration export."""
        with self.identity.work() as work:
            self._authorize(work, identity)
        if type(profile_id) is not str or not re.fullmatch(
                '[a-z][a-z0-9_-]{0,63}:[a-z][a-z0-9_-]{0,63}', profile_id):
            raise ProjectError('invalid', 'Invalid game profile identity')
        result = self.port.profile_source(profile_id)
        with self.identity.work() as work:
            self._authorize(work, identity)
        return result

    def enable_bundled(self, identity, resources, *, profile):
        """Enable a server-resolved recipe and its codecs as one conditional change."""
        with self.identity.work() as work:
            self._authorize(work, identity)
        with ExitStack() as locks:
            # Always acquire shared codecs in the same order, but run setup in
            # dependency order. A failure during setup leaves settings untouched.
            for resource in sorted(set(resources)):
                locks.enter_context(self.port.lock(resource, {'enabled': True}))
            prepared = self.port.prepare_activation(resources, profile)
            with self.identity.work(write=True) as work:
                self._authorize(work, identity)
                self.port.publish_activation(identity[0], prepared)

    def update(self, identity, resource, command):
        with self.identity.work() as work:
            self._authorize(work, identity)
        validate(command)
        with self.port.lock(resource, command['values']):
            # No configuration lock or database transaction spans plugin code.
            replay = self.port.check(resource, identity[0], command)
            prepared = None if replay else self.port.prepare(resource, command['values'])
            # Lock order: per-plugin -> authority DB -> registry -> configuration.
            # The writer reservation prevents revocation crossing publication.
            with self.identity.work(write=True) as work:
                self._authorize(work, identity)
                result = self.port.publish(resource, identity[0], command, prepared)
            # Cleanup is repeatable reconciliation; never run it under the DB lock.
            result['warnings'] = self.port.finish(resource)
            return result
