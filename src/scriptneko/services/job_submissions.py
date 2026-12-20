"""Conditional creation/reset with atomic import, replacement and durable receipt."""
from hashlib import sha256
import json
import re
from .job_controls import JobControls
from .projects import ProjectError
from .jobs import change_job
from .translation_events import ignore_translation_change, notify_translation


class JobSubmissions(JobControls):
    def __init__(self, work, identity, preparation, *, changed=ignore_translation_change):
        super().__init__(work, identity, changed=changed)
        self.preparation = preparation

    def check(self, work, uid, stamp, token, project_id, body, fingerprint):
        self.authorize(work, uid, stamp, token)
        project = work.jobs.metadata(project_id)
        if project is None:
            raise ProjectError('not_found', 'Project not found')
        from scriptneko.domain.module_access import require_module
        from .edits import EditError
        try:
            require_module(work.connection, uid, project_id, 'translation')
            require_module(work.connection, uid, project_id, 'dialogues')
        except EditError as error:
            raise ProjectError(error.code, str(error)) from None
        old = work.jobs.submission(body['operation_id'])
        if old:
            if (old['actor_id'], old['project_id'], old['request_hash']) != (uid, project_id, fingerprint):
                raise ProjectError('conflict', 'Operation identity already used')
            return project, None, old['result'] | {'replayed': True}
        if json.loads(project['metadata']).get('status') == 'draft':
            raise ProjectError('invalid', 'Project is not ready for translation')
        previous = work.jobs.latest(project_id, body['file_key'])
        expected = (body['previous_job_id'], body['revision'])
        actual = (previous['id'], previous['control_revision']) if previous else (None, None)
        if actual != expected:
            raise ProjectError('conflict', 'Latest job changed; read it before a new command')
        if previous and previous['state'] == 'running':
            raise ProjectError('conflict', 'Pause the running job and wait for its current call before reset')
        return project, previous, None

    def submit(self, uid, stamp, token, project_id, body):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
        fields = {'file_key', 'operation_id', 'action', 'previous_job_id', 'revision', 'confirm_retry'}
        if not isinstance(body, dict) or set(body) != fields:
            raise ProjectError('invalid', 'Expected file, action, previous job/revision, operation and confirmation')
        key = body['file_key']
        if (not isinstance(key, str) or not 1 <= len(key) <= 1024
                or any(c in key for c in ('\\', ':', '\0'))
                or any(p in {'', '.', '..'} for p in key.split('/'))):
            raise ProjectError('invalid', 'Relative file key required')
        try:
            key.encode('utf-8')
        except UnicodeError as error:
            raise ProjectError('invalid', 'Unicode file key required') from error
        if (not isinstance(body['operation_id'], str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}', body['operation_id'])
                or body['action'] not in ('create', 'reset') or type(body['confirm_retry']) is not bool):
            raise ProjectError('invalid', 'Invalid submission')
        if body['action'] == 'create':
            if body['previous_job_id'] is not None or body['revision'] is not None:
                raise ProjectError('invalid', 'Create requires no previous job')
        elif (not isinstance(body['previous_job_id'], str) or not 1 <= len(body['previous_job_id']) <= 128
              or type(body['revision']) is not int or not 0 <= body['revision'] < (1 << 53) - 1):
            raise ProjectError('invalid', 'Reset requires previous job and revision')
        if body['action'] == 'reset' and not body['confirm_retry']:
            raise ProjectError('conflict', 'Reset requires explicit confirmation of another API charge')
        fingerprint = sha256(json.dumps(dict(project_id=project_id, **body), sort_keys=True).encode()).hexdigest()
        with self.work() as work:
            project, previous, result = self.check(work, uid, stamp, token, project_id, body, fingerprint)
            if result:
                return result
        prepared = self.preparation.prepare(project, key, previous, uid)
        with self.work(write=True) as work:
            current, previous, result = self.check(work, uid, stamp, token, project_id, body, fingerprint)
            if result:
                return result
            if current != project:
                raise ProjectError('conflict', 'Project changed during preparation')
            if previous and previous['state'] not in {'completed', 'cancelled'}:
                change_job(work.jobs, previous, 'cancel', self.clock())
            job = self.preparation.publish(work, prepared, uid, project_id)
            result = dict(success=True, project_id=project_id, file_key=key, action=body['action'],
                          operation_id=body['operation_id'], previous_job_id=body['previous_job_id'],
                          previous_revision=body['revision'], job=job, replayed=False)
            work.jobs.submitted(body['operation_id'], uid, project_id, fingerprint, result)
            work.commit()
        notify_translation(self.changed, project_id, job['id'])
        return result
