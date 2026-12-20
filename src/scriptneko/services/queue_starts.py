"""Frozen global/project starts, explicit continuation and local preview."""

from hashlib import sha256
import json
import re

from .job_controls import JobControls
from .accounts import AccountError
from .jobs import JobError, change_job
from .translation_events import ignore_translation_change, notify_translation
from .projects import ProjectError
from .edits import EditError
from scriptneko.domain.module_access import effective_modules, require_module

MAX_FILES = 10000


def command_scope(command, required=()):
    if not isinstance(command, dict) or not set(required) <= set(command) or set(command) - {*required, 'project_id'}:
        raise ProjectError('invalid', 'Unexpected queue command fields')
    if 'project_id' in command and (not isinstance(command['project_id'], str)
            or not re.fullmatch('[a-f0-9]{32}', command['project_id'])):
        raise ProjectError('invalid', 'Expected canonical project_id')
    return command.get('project_id')


def metadata_revision(project):
    return sha256(project['metadata'].encode()).hexdigest()


def failure(error):
    if isinstance(error, (ProjectError, AccountError)) and error.code in {'unavailable','unauthenticated','forbidden'}:
        raise error
    # Do not persist arbitrary exception text or provider configuration.
    return 'changed' if getattr(error,'code',None) in {'conflict','source_changed'} else 'input'


class QueueStarts(JobControls):
    def __init__(self, work, identity, sources, preparation, *, changed=ignore_translation_change):
        super().__init__(work,identity, changed=changed)
        self.sources, self.preparation = sources, preparation

    def existing(self, work, uid, identity, project_id):
        operation = work.jobs.operation(identity)
        if operation and (operation['actor_id'], operation['project_id']) != (uid, project_id):
            raise ProjectError('conflict','Operation identity belongs to another administrator or scope')
        return operation

    def collect(self, uid, stamp, token, project_id=None):
        with self.work() as work:
            self.authorize(work,uid,stamp,token)
            projects, fence = work.jobs.projects(project_id), work.jobs.fence(project_id)
            if project_id is not None and not projects:
                raise ProjectError('not_found', 'Project not found')
            if project_id is not None and json.loads(projects[0]['metadata']).get('status','active') != 'active':
                raise ProjectError('conflict', 'Project must be active before starting')
            for project in projects:
                modules = effective_modules(work.connection, uid, project['id'], metadata=json.loads(project['metadata']))
                if project_id is not None and not (modules['dialogues'] and modules['translation']):
                    raise ProjectError('forbidden', 'Translation and dialogues must be enabled before starting')
            eligible = {project['id'] for project in projects
                        if all(effective_modules(work.connection, uid, project['id'], metadata=json.loads(project['metadata']))[name]
                               for name in ('dialogues', 'translation'))}
        items = []
        for project in projects:
            if project['id'] not in eligible:
                continue
            if json.loads(project['metadata']).get('status','active') != 'active':
                continue
            for key in self.sources.scan(project):
                with self.work() as work:
                    previous = work.jobs.latest_control(project['id'],key)
                    document_id = work.jobs.document_for(project['id'], key)
                if previous and previous['state'] != 'paused':
                    continue
                item = dict(project_id=project['id'],document_id=document_id,folder=project['folder'],file_key=key,
                            metadata_revision=metadata_revision(project),
                            job_id=previous['id'] if previous else None,
                            revision=previous['control_revision'] if previous else None,
                            action='resume' if previous else 'create',source_hash=None,error=None)
                try:
                    snapshot = self.sources.snapshot(project,key)
                    if not previous and snapshot['completed']:
                        continue
                    item['source_hash'] = snapshot['source_hash']
                except (OSError, ValueError) as error:
                    item['error'] = failure(error)
                if len(items) >= MAX_FILES:
                    raise ProjectError('too_large','Queue scope exceeds 10000 files; use individual file starts')
                items.append(item)
        return projects, fence, items

    def run(self, uid, stamp, token, command):
        with self.work() as work:
            self.authorize(work,uid,stamp,token)
            project_id = command_scope(command, ('operation_id',))
            if (not isinstance(command['operation_id'],str)
                    or not re.fullmatch('[A-Za-z0-9_-]{16,128}',command['operation_id'])):
                raise ProjectError('invalid','Expected operation_id')
            identity = command['operation_id']
            operation = self.existing(work,uid,identity,project_id)
        if operation:
            return self.advance(uid,stamp,token,identity,project_id)
        projects, fence, items = self.collect(uid,stamp,token,project_id)
        with self.work(write=True) as work:
            self.authorize(work,uid,stamp,token)
            if self.existing(work,uid,identity,project_id):
                return work.jobs.start_result(identity)
            if work.jobs.fence(project_id) != fence or work.jobs.projects(project_id) != projects:
                raise ProjectError('conflict','Queue or projects changed during source discovery')
            work.jobs.create_start(identity,uid,items,project_id)
            work.commit()
            return work.jobs.start_result(identity)

    def check_item(self, work, item, uid):
        # The administrator already owns this frozen operation. A retired
        # selection is a changed item, rather than a revoked module on a live
        # project: settle its rejection so later selected items can advance.
        project = work.jobs.metadata(item['project_id'])
        if not project:
            raise ProjectError('conflict', 'Project changed since queue selection')
        try:
            for module in ('dialogues', 'translation'):
                require_module(work.connection, uid, item['project_id'], module)
        except EditError as error:
            raise ProjectError(error.code, str(error)) from None
        if (project['folder'] != item['folder']
                or metadata_revision(project) != item['metadata_revision']
                or work.jobs.document_for(item['project_id'], item['file_key']) != item['document_id']):
            raise ProjectError('conflict','Project changed since queue selection')
        previous = work.jobs.latest_control(item['project_id'],item['file_key'])
        actual = (previous['id'],previous['control_revision']) if previous else (None,None)
        if actual != (item['job_id'],item['revision']):
            raise ProjectError('conflict','Job changed since queue selection')
        return project

    def advance(self, uid, stamp, token, identity, project_id):
        with self.work() as work:
            self.authorize(work,uid,stamp,token)
            operation = self.existing(work,uid,identity,project_id)
            if operation['state'] != 'pending':
                return work.jobs.start_result(identity)
            pending = work.jobs.next_item(identity)
            item = pending['scope']
            try:
                project = self.check_item(work,item,uid)
                problem = item['error']
            except ProjectError as error:
                problem = failure(error)
        prepared, units = None, None
        if not problem:
            try:
                # Parse-only preflight also skips empty sources with a disabled provider.
                units = self.sources.preview(project,item['file_key'],item['source_hash'])
                if item['action'] == 'create' and units:
                    prepared = self.preparation.prepare(project,item['file_key'],None,uid)
                    if prepared['raw_hash'] != item['source_hash']:
                        raise ProjectError('conflict','Source changed since queue selection')
            except (OSError, ValueError) as error:
                problem = failure(error)
        with self.work(write=True) as work:
            self.authorize(work,uid,stamp,token)
            operation = self.existing(work,uid,identity,project_id)
            current = work.jobs.next_item(identity)
            if operation['state'] != 'pending' or not current or current['position'] != pending['position']:
                return work.jobs.start_result(identity)
            job_id, state = None, 'rejected' if problem else 'started'
            # Roll back a partial import before recording a rejected item.
            work.begin_item()
            try:
                self.check_item(work,item,uid)
                if not problem:
                    if item['action'] == 'resume':
                        change_job(work.jobs,work.jobs.get(item['job_id']),'resume',self.clock())
                        job_id = item['job_id']
                    elif not units:
                        state = 'skipped'
                    else:
                        job_id = self.preparation.publish(work,prepared,uid,item['project_id'])['id']
                work.accept_item()
            except (ProjectError, JobError) as error:
                work.rollback_item()
                problem, state = failure(error), 'rejected'
            work.jobs.finish_item(identity,pending['position'],state,code=problem,job=job_id)
            work.commit()
            result = work.jobs.start_result(identity)
        if state == 'started' and job_id is not None:
            notify_translation(self.changed, item['project_id'], job_id)
        return result

    def preview(self, uid, stamp, token, command):
        with self.work() as work:
            self.authorize(work,uid,stamp,token)
        project_id = command_scope(command)
        projects, fence, items = self.collect(uid,stamp,token,project_id)
        by_id = {p['id']:p for p in projects}
        results = []
        for item in items:
            units, problem = 0, item['error']
            if not problem:
                try:
                    units = self.sources.preview(by_id[item['project_id']],item['file_key'],item['source_hash'])
                except (OSError,ValueError) as error:
                    problem = failure(error)
            results.append(dict(project_id=item['project_id'],folder=item['folder'],file_key=item['file_key'],action=item['action'],
                                units=units,code=problem,status='rejected' if problem else 'ready' if units else 'empty'))
        with self.work() as work:
            self.authorize(work,uid,stamp,token)
            if work.jobs.projects(project_id) != projects or work.jobs.fence(project_id) != fence:
                raise ProjectError('conflict','Queue or projects changed during preview')
            for item in items:
                self.check_item(work,item,uid)
        return dict(success=True,project_id=project_id,files=results,total=len(results),units=sum(row['units'] for row in results))
