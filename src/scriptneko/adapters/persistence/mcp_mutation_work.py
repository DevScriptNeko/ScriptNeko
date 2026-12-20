"""OAuth mutation authority shares the canonical command's SQLite transaction.

The wrapper does not create another connection or transaction. Command services
retain their repositories, role checks, receipts and delivery callbacks. A grant
must still be current immediately before committing the canonical command.
"""
import time

from scriptneko.services.mcp_workspace import MCPWorkspaceError
from .mcp_oauth import McpOAuthRepository
from .self_account import CredentialsRepository
from .projects import ProjectsRepository


class McpMutationWork:
    def __init__(self, work, oauth, principal, project_id, *, deadline=None):
        self._work = work
        self._oauth = oauth
        self._principal = principal
        self._project_id = project_id
        self._deadline = deadline

    def _check_deadline(self):
        if self._deadline is not None and time.monotonic() >= self._deadline:
            raise MCPWorkspaceError('timeout')

    def __getattr__(self, name):
        return getattr(self._work, name)

    def __setattr__(self, name, value):
        if name.startswith('_'):
            object.__setattr__(self, name, value)
        else:
            setattr(self._work, name, value)

    def _authorize(self):
        connection = self._work.connection
        if self._work.write is not True or not connection.in_transaction:
            raise ValueError('MCP authority requires an active writer transaction')
        repositories = (self._work.oauth, self._work.credentials, self._work.projects)
        if any(getattr(repository, 'conn', getattr(repository, 'connection', None)) is not connection
               for repository in repositories):
            raise ValueError('MCP repositories must share the writer connection')
        self._oauth.authorize_in_work(
            self, self._principal, self._project_id,
            required_scope='scriptneko:write',
        )

    def __enter__(self):
        self._check_deadline()
        self._work.__enter__()
        try:
            if self._work.write is not True:
                raise ValueError('MCP mutations require a writer transaction')
            connection = self._work.connection
            for name, repository in (
                ('oauth', McpOAuthRepository),
                ('credentials', CredentialsRepository),
                ('projects', ProjectsRepository),
            ):
                if not hasattr(self._work, name):
                    setattr(self._work, name, repository(connection))
            self._authorize()
            self._check_deadline()
            return self
        except BaseException:
            # __exit__ is not called automatically when __enter__ fails.
            import sys
            self._work.__exit__(*sys.exc_info())
            raise

    def commit(self):
        self._authorize()
        self._check_deadline()
        self._work.commit()

    def __exit__(self, *args):
        return self._work.__exit__(*args)


def guarded_work(factory, oauth, principal, project_id, *, deadline=None):
    """Bind a canonical work factory to one authenticated MCP command."""
    def create(**kwargs):
        return McpMutationWork(factory(**kwargs), oauth, principal, project_id, deadline=deadline)
    return create
