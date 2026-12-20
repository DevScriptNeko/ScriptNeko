"""File workflow: current authority, document identity, CAS and durable retries."""
from hashlib import sha256
import json
import re
from .edits import EditError
from .file_catalog import FileCatalog

STATUSES = ('untranslated', 'translated', 'edited', 'approved')
ROLE_MAX = {'translator': 1, 'proofreader': 2, 'editor': 3}
NEXT_ROLE = {'untranslated': 'translator', 'translated': 'proofreader', 'edited': 'editor', 'approved': None}


def max_status(roles, admin=False):
    return 3 if admin else max([ROLE_MAX[role] for role in roles if role in ROLE_MAX] or [0])


def can_assign(user, status):
    required = NEXT_ROLE[status]
    return bool(user['is_active'] and (user['role'] == 'admin' or required is None or required in user['effective_roles']))


def text(value, label):
    if not isinstance(value, str) or not value:
        raise EditError('invalid', label + ' required')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise EditError('invalid', label + ' must be Unicode') from error
    return value


class FileWorkflow:
    def __init__(self, work, sources):
        self.work, self.sources = work, sources

    @staticmethod
    def document(repo, project_id, document_id):
        text(document_id, 'Document ID')
        document = repo.document(project_id, document_id)
        if not document:
            raise EditError('not_found', 'Document not found in project')
        return document

    def members(self, actor, project_id):
        with self.work() as work:
            work.workflow.authorize(actor, project_id, module=None)
            project = work.projects.get(project_id)
            return dict(success=True, users=work.workflow.members(project.id))

    def read(self, actor, project_id, document_id):
        with self.work() as work:
            FileCatalog.authorize(work.workflow, actor, project_id)
            document = self.document(work.workflow, project_id, document_id)
            return dict(success=True, workflow=work.workflow.snapshot(document),
                        users=work.workflow.members(project_id))

    def resolve(self, actor, project_id, values):
        """Register a verified unsynced source, without writing on catalogue GET."""
        if not isinstance(values, dict) or set(values) != {'file_key'}:
            raise EditError('invalid', 'Only file_key is required')
        key = text(values['file_key'], 'Relative file key')
        if len(key) > 1024 or any(c in key for c in ('\\', ':', '\0')) or any(p in {'', '.', '..'} for p in key.split('/')):
            raise EditError('invalid', 'Invalid relative file key')
        with self.work() as work:
            FileCatalog.authorize(work.workflow, actor, project_id)
            project = work.projects.get(project_id)
            existing = work.workflow.find(project_id, key)
        if existing:
            return self.read(actor, project_id, existing)
        sources = self.sources.scan(project)
        with self.work(write=True) as work:
            FileCatalog.authorize(work.workflow, actor, project_id)
            current = work.projects.get(project_id)
            if FileCatalog.source_settings(project) != FileCatalog.source_settings(current):
                raise EditError('conflict', 'Source settings changed; reload files')
            existing = work.workflow.find(project_id, key)
            if not existing and key not in sources:
                raise EditError('not_found', 'File is not a registered document or current source')
            identity = existing or work.workflow.ensure(project_id, key)
            result = dict(success=True, workflow=work.workflow.snapshot(
                self.document(work.workflow, project_id, identity)),
                users=work.workflow.members(current.id))
            work.commit()
            return result

    def update(self, actor, project_id, document_id, values):
        if not isinstance(values, dict) or set(values) not in (
            {'status', 'revision', 'operation_id'}, {'user_id', 'revision', 'operation_id'}
        ):
            raise EditError('invalid', 'Exactly one of status/user_id plus revision and operation_id required')
        revision, operation = values['revision'], values['operation_id']
        if type(revision) is not int or not 0 <= revision < (1 << 63) - 1:
            raise EditError('invalid', 'Nonnegative revision required')
        if not isinstance(operation, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', operation):
            raise EditError('invalid', 'Valid operation ID required')
        assign = 'user_id' in values
        if assign:
            user_id = values['user_id']
            if user_id is not None and (type(user_id) is not int or not 0 < user_id < 1 << 63):
                raise EditError('invalid', 'user_id must be a positive integer or null')
        else:
            status = values['status']
            if not isinstance(status, str) or status not in STATUSES:
                raise EditError('invalid', 'Invalid pipeline status')
        text(document_id, 'Document ID')
        text(project_id, 'Project ID')
        fingerprint = sha256(json.dumps([project_id, document_id, {k:v for k,v in values.items() if k!='operation_id'}], sort_keys=True).encode()).hexdigest()
        with self.work(write=True) as work:
            repo = work.workflow
            policy = FileCatalog.authorize(repo, actor, project_id)
            if assign and not policy['admin']:
                raise EditError('sign_in_required' if actor.user_id is None else 'forbidden', 'Administrator required')
            if not assign and (policy['max_status'] < 1 or STATUSES.index(status) > policy['max_status']):
                raise EditError('role_forbidden', 'Insufficient project role for this status')
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'Operation ID already used for another request')
                return receipt['result']
            document = self.document(repo, project_id, document_id)
            before = repo.snapshot(document)
            if before['revision'] != revision:
                raise EditError('conflict', 'File workflow changed; reload before saving')
            if assign:
                if user_id is not None:
                    user = next((u for u in repo.members(project_id) if u['id']==user_id), None)
                    if not user or not can_assign(user, before['pipeline_status']):
                        raise EditError('forbidden', 'Assignee must be an active project member with the required role')
                repo.assign(document_id, user_id, actor.user_id)
            else:
                repo.set_status(document_id, status, actor.user_id)
            repo.advance(document_id)
            result = dict(success=True, workflow=repo.snapshot(document))
            repo.record(actor.key, operation, fingerprint, result)
            work.commit()
            return result
