"""Session-authorized administrative reads, independent of the job runner."""

import re
from .accounts import AccountError
from .projects import ProjectError
from .jobs import STATES


def number(query, name, default, maximum):
    value = query.get(name, str(default))
    if not isinstance(value, str) or not re.fullmatch('[0-9]{1,6}', value) or not 1 <= int(value) <= maximum:
        raise ProjectError('invalid', 'Invalid pagination')
    return int(value)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z0-9_-]{1,128}', value):
        raise ProjectError('invalid', 'Invalid identity')
    return value


class JobQueries:
    def __init__(self, work, identity):
        self.work, self.identity = work, identity

    def authorize(self, work, uid, stamp, token):
        user = self.identity.authorize_credentials(work.credentials, uid, stamp, token)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def list(self, uid, stamp, token, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            if set(query) - {'page', 'per_page', 'project_id', 'state'}:
                raise ProjectError('invalid', 'Unsupported query')
            page, per_page = number(query,'page',1,100000), number(query,'per_page',50,100)
            project, state = query.get('project_id'), query.get('state')
            if 'project_id' in query and work.jobs.project(identifier(project)) is None:
                raise ProjectError('not_found', 'Project not found')
            if 'state' in query and state not in STATES:
                raise ProjectError('invalid', 'Invalid job state')
            return work.jobs.page(page, per_page, project, state)

    def detail(self, uid, stamp, token, identity, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            identifier(identity)
            if set(query) - {'page', 'per_page', 'include_result', 'results_page'}:
                raise ProjectError('invalid', 'Unsupported query')
            include = query.get('include_result', 'false')
            if include not in {'true', 'false'} or ('results_page' in query and include != 'true'):
                raise ProjectError('invalid', 'Explicit include_result=true required for result pages')
            return work.jobs.detail(identity, number(query,'page',1,100000),
                number(query,'per_page',50,100), include == 'true', number(query,'results_page',1,100000))

    def exchange(self, uid, stamp, token, identity, attempt_id, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            identifier(identity)
            identifier(attempt_id)
            if query:
                raise ProjectError('invalid', 'Provider exchange accepts no query parameters')
            return work.jobs.exchange(identity, attempt_id)

    def batch(self, uid, stamp, token, identity, batch_id, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            identifier(identity)
            identifier(batch_id)
            if set(query) - {'page', 'per_page'}:
                raise ProjectError('invalid', 'Unsupported batch query')
            return work.jobs.batch(identity, batch_id, number(query, 'page', 1, 100000),
                                   number(query, 'per_page', 100, 100))
