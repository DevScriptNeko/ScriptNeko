"""One edit transaction for browser, desktop, review, import and AI results."""
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Protocol


MAX_EDITS = 10_000
SOURCE_FIELDS = frozenset({'source_text', 'speaker', 'unit_order'})


class EditError(ValueError):
    def __init__(self, code, message, current=None, *, rejected_operation_id=None):
        super().__init__(message)
        self.code, self.current = code, current
        self.rejected_operation_id = rejected_operation_id


@dataclass(frozen=True)
class Actor:
    user_id: int | None = None
    guest_key: str = ''
    guest_stamp: str = ''

    @property
    def key(self):
        return f'user:{self.user_id}' if self.user_id is not None else 'guest:' + self.guest_key


@dataclass(frozen=True)
class Edit:
    project_id: str
    document_id: str
    entry_id: int
    expected_revision: int
    changes: dict


class EditsRepository(Protocol):
    def authorize(self, actor: Actor, project_id: str, surface: str) -> dict: ...
    def entry(self, entry_id: int) -> dict | None: ...
    def batch_entries(self, project_id: str, max_entries: int, max_characters: int, *, document_id: str | None = None, entry_status: str | None = None) -> list[dict]: ...
    def receipt(self, actor_key: str, operation_id: str) -> dict | None: ...
    def save(self, entry: dict, changes: dict, actor: Actor, operation_id: str, ip: str, surface: str) -> dict: ...
    def record_operation(self, actor_key: str, operation_id: str, fingerprint: str, result: dict): ...


class EditWork(Protocol):
    edits: EditsRepository
    def __enter__(self) -> 'EditWork': ...
    def __exit__(self, *args): ...
    def commit(self): ...


ENTRY_FIELDS = ('id', 'unit_id', 'source_text', 'target_text', 'speaker', 'unit_order',
                'last_edited_by', 'last_modified', 'is_locked', 'last_edited_ip',
                'lock_note', 'entry_status', 'revision', 'project_id', 'document_id', 'file_key')


def entry_snapshot(entry):
    """Public receipt/current projection; storage paths never become identities."""
    return {field: entry[field] for field in ENTRY_FIELDS}


class EditService:
    def __init__(self, unit_of_work, validate=None, deliver=None):
        self.unit_of_work = unit_of_work
        self.validate = validate or (lambda event: None)
        self.deliver = deliver or (lambda: None)

    def update_entry(self, actor, project_id, document_id, entry_id, body, *, ip=''):
        """Browser command; transport cannot select actor, surface or source edits."""
        if not isinstance(body, dict) or set(body) - {'changes', 'expected_revision', 'operation_id'}:
            raise EditError('invalid', 'changes, expected_revision and operation_id required')
        if 'expected_revision' not in body:
            raise EditError('precondition', 'expected_revision required; reload the entry')
        if set(body) != {'changes', 'expected_revision', 'operation_id'}:
            raise EditError('invalid', 'changes, expected_revision and operation_id required')
        return self.apply(actor, [Edit(project_id, document_id, entry_id,
            body['expected_revision'], body['changes'])], body['operation_id'], surface='editor', ip=ip)

    def update_native(self, actor, project_id, document_id, entry_id, body, *, ip=''):
        """Device text command; identity and native surface belong to the host."""
        if not isinstance(body, dict) or set(body) - {'target_text', 'expected_revision', 'operation_id'}:
            raise EditError('invalid', 'Unsupported native fields')
        if 'expected_revision' not in body:
            raise EditError('precondition', 'expected_revision required; reload the entry')
        if set(body) != {'target_text', 'expected_revision', 'operation_id'}:
            raise EditError('invalid', 'target_text, expected_revision and operation_id required')
        return self.apply(actor, [Edit(project_id, document_id, entry_id,
            body['expected_revision'], {'target_text':body['target_text']})], body['operation_id'], surface='native', ip=ip)

    def update_review(self, actor, project_id, document_id, body, *, ip=''):
        """One document's reviewed translations; no client-selected metadata."""
        if not isinstance(body, dict) or set(body) != {'edits', 'operation_id'}:
            raise EditError('invalid', 'edits and operation_id required')
        rows = body['edits']
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_EDITS:
            raise EditError('invalid', f'Supply 1–{MAX_EDITS} edits')
        edits = []
        for row in rows:
            if not isinstance(row, dict) or set(row) - {'id', 'expected_revision', 'target_text'}:
                raise EditError('invalid', 'Unsupported review fields')
            if 'expected_revision' not in row:
                raise EditError('precondition', 'expected_revision required; reload the entry')
            if set(row) != {'id', 'expected_revision', 'target_text'}:
                raise EditError('invalid', 'id, expected_revision and target_text required')
            edits.append(Edit(project_id, document_id, row['id'], row['expected_revision'],
                              {'target_text': row['target_text']}))
        return self.apply(actor, edits, body['operation_id'], surface='review', ip=ip)

    def apply(self, actor, edits, operation_id, *, surface='editor', ip=''):
        with self.unit_of_work(write=True) as work:
            result = self.apply_in_work(work, actor, edits, operation_id, surface=surface, ip=ip)
            work.commit()
        self.publish()
        return result

    def publish(self):
        try:
            self.deliver()
        except Exception:
            pass  # persisted outbox is retried independently of the saved receipt

    def apply_in_work(self, work, actor, edits, operation_id, *, surface='editor', ip=''):
        self.validate_actor(actor)
        if not isinstance(operation_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', operation_id):
            raise EditError('invalid', 'operation_id of 16–128 URL-safe characters required')
        if not isinstance(edits, (list, tuple)) or not 1 <= len(edits) <= MAX_EDITS:
            raise EditError('invalid', f'Supply 1–{MAX_EDITS} edits')
        if not isinstance(surface, str) or surface not in {'editor', 'native', 'review', 'bulk', 'copy', 'ai', 'import', 'mcp'}:
            raise EditError('invalid', 'Unknown edit surface')
        if any(not isinstance(e, Edit) or type(e.entry_id) is not int for e in edits):
            raise EditError('invalid', 'Typed Edit with integer entry_id required')
        if len({e.entry_id for e in edits}) != len(edits):
            raise EditError('invalid', 'Duplicate entry in operation')
        for edit in edits:
            if type(edit.expected_revision) is not int or not 0 <= edit.expected_revision < (1 << 63) - 1:
                raise EditError('precondition', 'expected_revision required; reload the entry')
            if not 1 <= edit.entry_id <= (1 << 63) - 1 or any(not isinstance(value, str) or not value or len(value) > 128 for value in (edit.project_id, edit.document_id)):
                raise EditError('invalid', 'Project, document and entry IDs required')
            for value in (edit.project_id, edit.document_id):
                self._unicode(value)
            changes = edit.changes
            if not isinstance(changes, dict) or not changes or changes.keys() - SOURCE_FIELDS - {'target_text', 'entry_status', 'is_locked', 'lock_note'}:
                raise EditError('invalid', 'Unsupported edit fields')
            if changes.keys() & SOURCE_FIELDS and surface != 'import':
                raise EditError('invalid', 'Source changes require a reviewed import')
            if 'unit_order' in changes and (type(changes['unit_order']) is not int or not 0 <= changes['unit_order'] < 1 << 63):
                raise EditError('invalid', 'Invalid unit order')
            for field in ('target_text', 'lock_note', 'source_text', 'speaker'):
                if field == 'speaker' and changes.get(field) is None:
                    continue
                if field in changes and (not isinstance(changes[field], str) or len(changes[field]) > 1000000):
                    raise EditError('invalid', f'{field} must be text up to 1000000 characters')
                if field in changes:
                    self._unicode(changes[field])
            if 'entry_status' in changes and changes['entry_status'] not in ('untranslated', 'translated', 'edited', 'approved'):
                raise EditError('invalid', 'Invalid entry status')
            if 'is_locked' in changes and type(changes['is_locked']) is not bool:
                raise EditError('invalid', 'is_locked must be boolean')
        fingerprint = sha256(json.dumps({'surface': surface, 'edits': [e.__dict__ for e in edits]}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        # Actor and surface are fixed for this command. Preserve first-seen
        # project order and check each project again on every receipt replay.
        project_ids = dict.fromkeys(edit.project_id for edit in edits)
        policies = {project: work.edits.authorize(actor, project, surface) for project in project_ids}
        # Current command authority also applies to historical receipt replay.
        for edit in edits:
            policy = policies[edit.project_id]
            if not policy['admin'] and policy['max_status'] < 1:
                raise EditError('role_forbidden', 'A dialogue editing role is required')
            if edit.changes.keys() & (SOURCE_FIELDS | {'is_locked', 'lock_note'}) and not policy['admin']:
                raise EditError('role_forbidden', 'Administrator required for this change')
            status = edit.changes.get('entry_status')
            if status and ('untranslated', 'translated', 'edited', 'approved').index(status) > policy['max_status']:
                raise EditError('role_forbidden', 'Insufficient project role for this status')
        receipt = work.edits.receipt(actor.key, operation_id)
        if receipt:
            if receipt['fingerprint'] != fingerprint:
                raise EditError('operation_conflict', 'operation_id was already used for different changes')
            return receipt['result']
        prepared = []
        for edit in edits:
            entry = work.edits.entry(edit.entry_id)
            if not entry or (entry['project_id'], entry['document_id']) != (edit.project_id, edit.document_id):
                raise EditError('not_found', 'Entry not found in document')
            if entry['revision'] != edit.expected_revision:
                raise EditError('conflict', 'Entry changed since it was loaded; local text has been preserved', entry_snapshot(entry))
            if entry['is_locked'] and edit.changes.keys() & (SOURCE_FIELDS | {'target_text'}):
                raise EditError('locked', 'Unlock the entry before changing its text', entry_snapshot(entry))
            if surface == 'copy' and edit.changes.get('target_text') != entry['source_text']:
                raise EditError('invalid', 'Copy target must equal the source at the expected revision')
            event = {'project_id': edit.project_id,
                     'document_id': edit.document_id, 'entry_id': edit.entry_id,
                     'source': edit.changes.get('source_text', entry.get('source_text') or ''), 'text': edit.changes.get('target_text', entry.get('target_text') or ''),
                     'changes': dict(edit.changes), 'user_id': actor.user_id, 'surface': surface,
                     'expected_revision': edit.expected_revision, 'operation_id': operation_id}
            try:
                self.validate(event)
            except EditError as error:
                # Only this veto follows the receipt lookup and precedes every
                # write. A general 400 can still mask a committed earlier try.
                if error.code == 'invalid' and surface in {'editor', 'review'}:
                    raise EditError(error.code, str(error), rejected_operation_id=operation_id) from error
                raise
            prepared.append((entry, edit.changes))
        # No writes until every target, permission and validator has passed.
        results = [entry_snapshot(work.edits.save(entry, changes, actor, operation_id, ip, surface))
                   for entry, changes in prepared]
        result = {'success': True, 'entries': results, 'operation_id': operation_id}
        work.edits.record_operation(actor.key, operation_id, fingerprint, result)
        return result

    @classmethod
    def validate_actor(cls, actor):
        if not isinstance(actor, Actor) or (actor.user_id is not None and (type(actor.user_id) is not int or not 1 <= actor.user_id <= (1 << 63) - 1)):
            raise EditError('invalid', 'Actor with a positive integer user_id required')
        if not isinstance(actor.guest_key, str) or not isinstance(actor.guest_stamp, str):
            raise EditError('invalid', 'Guest identity must be text')
        for value in (actor.guest_key, actor.guest_stamp):
            cls._unicode(value)

    @staticmethod
    def _unicode(value):
        try:
            value.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise EditError('invalid', 'Text must contain valid Unicode') from exc
