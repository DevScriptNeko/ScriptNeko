"""Canonical, account-bound labels with project isolation and assignment CAS."""
from hashlib import sha256
import json
import re
import time
import unicodedata
from uuid import uuid4

from .edits import Actor, EditError
from .projects import ProjectsService, ProjectError

MAX_TAGS = 20
MAX_CATALOG = 2000
COLORS = {'#a78bfa', '#60a5fa', '#34d399', '#fbbf24', '#fb7185', '#94a3b8'}
ID = re.compile(r'[0-9a-f]{32}')
DOCUMENT = re.compile(r'(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})')


def identity(value, pattern=ID):
    if type(value) is not str or not pattern.fullmatch(value):
        raise EditError('invalid', 'Canonical identity required')
    return value


def integer(value, maximum=9007199254740991):
    if type(value) is not int or not 0 <= value <= maximum:
        raise EditError('invalid', 'A nonnegative integer is required')
    return value


def text(value, maximum=80, *, required=False):
    if type(value) is not str:
        raise EditError('invalid', 'Unicode text is required')
    value = unicodedata.normalize('NFKC', value).strip()
    if len(value) > maximum or (required and not value) or any(unicodedata.category(c).startswith('C') for c in value):
        raise EditError('invalid', 'Invalid dialogue tag text')
    return value


def fields(body, required):
    if type(body) is not dict or set(body) != set(required):
        raise EditError('invalid', 'Unsupported dialogue tag command fields')


def author(value):
    actor = value if isinstance(value, Actor) else Actor(value)
    if type(actor.user_id) is not int or actor.user_id < 1 or actor.guest_key or actor.guest_stamp:
        raise EditError('sign_in_required', 'An authenticated account is required')
    return actor


def policy(work, actor, project_id, *, write=False):
    identity(project_id)
    try:
        ProjectsService._project(work.projects, actor.user_id, project_id)
    except ProjectError as error:
        raise EditError(error.code, str(error)) from None
    result = work.edits.authorize(actor, project_id, 'review')
    if write and result['max_status'] < 1:
        raise EditError('forbidden', 'Translation permission is required')
    return result


class DialogueTags:
    def __init__(self, work_factory, changed=lambda *args: None, *, clock=time.time):
        self.work, self.changed, self.clock = work_factory, changed, clock

    def authorize(self, uid, project_id, *, write=False):
        with self.work() as work:
            return policy(work, author(uid), project_id, write=write)

    @staticmethod
    def replay(work, actor, action, project_id, target, body, source='browser', expected_entry_revision=None):
        op = identity(body['operation_id'])
        fingerprint = sha256(json.dumps([action, project_id, target, body, source, expected_entry_revision], sort_keys=True,
                ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()).hexdigest()
        receipt = work.tags.receipt(actor.key, op)
        if receipt and receipt['fingerprint'] != fingerprint:
            raise EditError('operation_conflict', 'Operation identity was used for another command')
        return op, fingerprint, receipt['result'] if receipt else None

    def notify(self, project_id, entry_id=None):
        try:
            self.changed(project_id, entry_id)
        except Exception:
            pass  # Committed state remains available through canonical reads.

    @staticmethod
    def entry(work, project_id, document_id, entry_id, *, write=False):
        identity(document_id, DOCUMENT)
        integer(entry_id)
        row = work.edits.entry(entry_id)
        if not row or (row['project_id'], row['document_id']) != (project_id, document_id):
            raise EditError('not_found', 'Dialogue does not belong to this document')
        if write and row['is_locked']:
            raise EditError('locked', 'Unlock the dialogue before changing tags')
        return row

    def catalog(self, uid, project_id, *, q='', limit=100, offset=0):
        q = text(q).casefold()
        integer(limit, 100)
        integer(offset)
        if not limit:
            raise EditError('invalid', 'Page size must be positive')
        with self.work() as work:
            authority = policy(work, author(uid), project_id)
            rows, total = work.tags.names(project_id, q, limit, offset)
        return dict(success=True, tags=rows, total=total, limit=limit, offset=offset,
                    can_edit=authority['max_status'] >= 1)

    def create(self, uid, project_id, body):
        fields(body, {'name', 'color', 'operation_id'})
        name, color = text(body['name'], required=True), body['color']
        if type(color) is not str or color not in COLORS:
            raise EditError('invalid', 'Choose a supported tag color')
        actor, now = author(uid), self.clock()
        with self.work(write=True) as work:
            policy(work, actor, project_id, write=True)
            op, fingerprint, replay = self.replay(work, actor, 'create', project_id, None, body)
            if replay:
                return replay
            if work.tags.count(project_id) >= MAX_CATALOG:
                raise EditError('too_large', 'Project tag catalogue is full')
            tag_id = uuid4().hex
            work.tags.create(project_id, tag_id, name, color, actor.user_id, now)
            result = dict(success=True, tag=work.tags.public(work.tags.tag(project_id, tag_id)))
            work.tags.record(actor.key, op, fingerprint, result)
            work.commit()
        self.notify(project_id)
        return result

    def update(self, uid, project_id, tag_id, body):
        identity(tag_id)
        fields(body, {'name', 'color', 'expected_revision', 'operation_id'})
        name, color = text(body['name'], required=True), body['color']
        integer(body['expected_revision'])
        if type(color) is not str or color not in COLORS:
            raise EditError('invalid', 'Choose a supported tag color')
        actor = author(uid)
        with self.work(write=True) as work:
            policy(work, actor, project_id, write=True)
            op, fingerprint, replay = self.replay(work, actor, 'update', project_id, tag_id, body)
            if replay:
                return replay
            tag = work.tags.tag(project_id, tag_id)
            if not tag:
                raise EditError('not_found', 'Tag not found in project')
            if tag['revision'] != body['expected_revision']:
                raise EditError('conflict', 'Tag changed; reload it before saving')
            work.tags.update(tag_id, name, color, tag['revision'], actor.user_id, self.clock())
            result = dict(success=True, tag=work.tags.public(work.tags.tag(project_id, tag_id)))
            work.tags.record(actor.key, op, fingerprint, result)
            work.commit()
        self.notify(project_id)
        return result

    def read(self, uid, project_id, document_id, entry_id):
        with self.work() as work:
            authority = policy(work, author(uid), project_id)
            entry = self.entry(work, project_id, document_id, entry_id)
            result = work.tags.state(project_id, entry_id)
        return dict(success=True, **result, entry_revision=entry['revision'],
                    can_edit=authority['max_status'] >= 1 and not bool(entry['is_locked']))

    def assign(self, uid, project_id, document_id, entry_id, body, *, source='browser', expected_entry_revision=None):
        fields(body, {'tag_ids', 'expected_revision', 'operation_id'})
        ids = body['tag_ids']
        if type(ids) is not list or len(ids) > MAX_TAGS or len(ids) != len(set(identity(item) for item in ids)):
            raise EditError('invalid', 'Choose at most 20 unique project tags')
        integer(body['expected_revision'])
        if expected_entry_revision is not None:
            integer(expected_entry_revision)
        if source not in {'browser', 'mcp', 'ai'}:
            raise EditError('invalid', 'Unsupported trusted tag origin')
        actor, now = author(uid), self.clock()
        with self.work(write=True) as work:
            policy(work, actor, project_id, write=True)
            entry = self.entry(work, project_id, document_id, entry_id)
            op, fingerprint, replay = self.replay(work, actor, 'assign', project_id,
                [document_id, entry_id], body, source, expected_entry_revision)
            if replay:
                return replay
            if entry['is_locked']:
                raise EditError('locked', 'Unlock the dialogue before changing tags')
            if expected_entry_revision is not None and entry['revision'] != expected_entry_revision:
                raise EditError('conflict', 'Dialogue text changed since the AI tag suggestion')
            before = work.tags.state(project_id, entry_id)
            if before['revision'] != body['expected_revision']:
                raise EditError('conflict', 'Dialogue tags changed; reload before saving')
            for tag_id in ids:
                if not work.tags.tag(project_id, tag_id):
                    raise EditError('not_found', 'Tag does not belong to this project')
            old_ids = {row['id'] for row in before['tags']}
            work.tags.replace(project_id, document_id, entry_id, old_ids, set(ids),
                              before['revision'], actor.user_id, source, now)
            result = dict(success=True, **work.tags.state(project_id, entry_id),
                          entry_revision=entry['revision'], can_edit=True)
            work.tags.record(actor.key, op, fingerprint, result)
            work.commit()
        self.notify(project_id, entry_id)
        return result

    def entries(self, uid, project_id, tag_id, *, q='', limit=50, offset=0):
        identity(tag_id)
        q = text(q, 200)
        integer(limit, 100)
        integer(offset)
        if not limit:
            raise EditError('invalid', 'Page size must be positive')
        with self.work() as work:
            policy(work, author(uid), project_id)
            tag = work.tags.tag(project_id, tag_id)
            if not tag:
                raise EditError('not_found', 'Tag not found in project')
            rows, total = work.tags.entries(project_id, tag_id, q, limit, offset)
        return dict(success=True, tag=work.tags.public(tag), entries=rows, total=total, limit=limit, offset=offset)
