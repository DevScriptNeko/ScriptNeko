"""Atomic pause of an observed queue, with durable acknowledgements."""

from hashlib import sha256
import json
import re

from .job_controls import JobControls
from .jobs import change_job
from .projects import ProjectError
from .queue_starts import command_scope
from .translation_events import notify_projects


def revision(rows, starts, epoch, project_id=None):
    # Control revisions include runner transitions, so an ABA is also a conflict.
    scope = [(row['id'], row['control_revision']) for row in rows]
    return sha256(json.dumps([project_id,scope,starts,epoch], separators=(',', ':')).encode()).hexdigest()


class QueueControls(JobControls):
    def read(self, uid, stamp, token, query=None):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            project_id = command_scope({} if query is None else query)
            if project_id is not None and not work.jobs.project(project_id):
                raise ProjectError('not_found', 'Project not found')
            rows = work.jobs.pause_candidates(project_id)
            epoch, starts = work.jobs.start_scope(project_id)
            return dict(success=True, project_id=project_id, revision=revision(rows,starts,epoch,project_id), count=len(rows), pending_starts=len(starts))

    def pause(self, uid, stamp, token, command):
        with self.work(write=True) as work:
            self.authorize(work, uid, stamp, token)
            project_id = command_scope(command, ('operation_id', 'revision'))
            if (not isinstance(command['operation_id'], str)
                    or not re.fullmatch('[A-Za-z0-9_-]{16,128}', command['operation_id'])
                    or not isinstance(command['revision'], str)
                    or not re.fullmatch('[a-f0-9]{64}', command['revision'])):
                raise ProjectError('invalid', 'Expected operation_id and queue revision')
            operation = command['operation_id']
            old = work.jobs.queue_receipt(operation)
            if old:
                if (old['actor_id'], old['revision'],old['project_id']) != (uid, command['revision'],project_id):
                    raise ProjectError('conflict', 'Operation identity already used')
                return {'interrupted_starts':0,'project_id':old['project_id']} | old['result'] | {'replayed': True}
            if project_id is not None and not work.jobs.project(project_id):
                raise ProjectError('not_found', 'Project not found')
            rows = work.jobs.pause_candidates(project_id)
            epoch, starts = work.jobs.start_scope(project_id)
            if revision(rows,starts,epoch,project_id) != command['revision']:
                raise ProjectError('conflict', 'Queue changed; review it before a new command')
            paused = 0
            for row in rows:
                change_job(work.jobs, row, 'pause', self.clock())
                paused += row['state'] == 'queued'
            result = dict(success=True, operation_id=operation, project_id=project_id, revision=command['revision'],
                          affected=len(rows), paused=paused, pause_requested=len(rows)-paused,
                          replayed=False, interrupted_starts=len(starts))
            work.jobs.interrupt_starts(project_id)
            work.jobs.save_queue_receipt(operation, uid, command['revision'], result,project_id)
            work.commit()
        notify_projects(self.changed, rows)
        return result
