"""Explicit administrator package previews and disabled installation commands."""
from .accounts import AccountError
from .projects import ProjectError


class PluginPackages:
    def __init__(self, port, identity):
        self.port, self.identity = port, identity

    def authorize(self, identity, work=None):
        if work is None:
            with self.identity.work() as current:
                return self.authorize(identity, current)
        user = self.identity.authorize_credentials(work.credentials, *identity)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def repository(self, identity, command):
        self.authorize(identity)
        if type(command) is not dict or set(command) != {'url'}:
            raise ProjectError('invalid', 'Expected a repository catalog URL')
        result = self.port.repository(identity[0], command['url'])
        self.authorize(identity)
        return result

    def upload(self, identity, stream):
        self.authorize(identity)
        result = self.port.upload(identity[0], stream)
        self.authorize(identity)
        return result

    def package(self, identity, command):
        self.authorize(identity)
        if type(command) is not dict or set(command) != {'catalog_id', 'plugin_id'}:
            raise ProjectError('invalid', 'Expected catalog_id and plugin_id')
        result = self.port.package(identity[0], **command)
        self.authorize(identity)
        return result

    def install(self, identity, command):
        self.authorize(identity)
        if type(command) is not dict or set(command) != {'preview_id'}:
            raise ProjectError('invalid', 'Expected preview_id')
        # Network and archive parsing finish before reserving the authority DB.
        # The reservation prevents a role/session revocation crossing publication.
        with self.identity.work(write=True) as work:
            self.authorize(identity, work)
            return self.port.install(identity[0], command['preview_id'])
