"""Explicit preparation of unseen units, separate from paged review reads."""
import re
from .document_imports import DocumentImports
from .edits import EditError, EditService

MAX_ENTRIES = 10000
MAX_TEXT_BYTES = 16 * 1024 * 1024


class ReviewDocuments:
    def __init__(self, work, transfers, changed):
        self.work, self.transfers, self.changed = work, transfers, changed

    @staticmethod
    def identity(value):
        if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
            raise EditError('invalid', 'Expected a project or document ID')

    def prepare(self, actor, project_id, body):
        self.identity(project_id)
        selector = DocumentImports.selector(body, recipe=True)
        if 'document_id' in selector:
            self.identity(selector['document_id'])
        plan = DocumentImports.call(self.transfers.preview, actor, project_id, selector, body.get('recipe_name'),
                                    include_reviewed=True, surface='review')
        new = [change for change in plan['changes'] if change['kind'] == 'new']
        # Check both incoming and already stored material before any entry write.
        incoming_bytes = sum(len((unit.get(field) or '').encode('utf-8'))
                             for unit in plan['units'] for field in ('key','source','target','speaker'))
        if len(plan['revisions']) + len(new) > MAX_ENTRIES or incoming_bytes > MAX_TEXT_BYTES:
            raise EditError('too_large', 'Document exceeds review limits')
        with self.work() as work:
            work.edits.authorize(actor, project_id, 'review')
            document = work.document(project_id, plan['document_id'])
            _, stored_bytes = work.size(document)
            new_bytes = sum(len((change["incoming"].get(field) or "").encode("utf-8"))
                            for change in new for field in ("key","source","target","speaker"))
            if stored_bytes + new_bytes > MAX_TEXT_BYTES:
                raise EditError("too_large", "Document exceeds review limits")
        if new or (plan['id'] and body.get('recipe_name')):
            choices = {change['key']: 'import' if change['kind'] == 'new' else 'keep' for change in plan['changes']}
            DocumentImports.call(self.transfers.apply, actor, project_id, plan['id'], choices, surface='review')
            self.changed(project_id)
        # An import may publish outside its transaction; do not return data after revoke.
        with self.work() as work:
            work.edits.authorize(actor, project_id, 'review')
            work.document(project_id, plan['document_id'])
        conflicts = [{'key': change['key'], 'kind': change['kind']} for change in plan['changes'] if change['kind'] != 'new']
        return dict(success=True, project_id=project_id, document_id=plan['document_id'],
                    filename=plan['file_key'], added=len(new), conflicts=conflicts)

    def read(self, actor, project_id, document_id, *, limit=200, offset=0, snapshot=None):
        EditService.validate_actor(actor)
        self.identity(project_id); self.identity(document_id)
        if type(limit) is not int or not 1 <= limit <= 500 or type(offset) is not int or not 0 <= offset <= MAX_ENTRIES:
            raise EditError('invalid', 'Invalid review pagination')
        if snapshot is not None and (not isinstance(snapshot,str) or not re.fullmatch('[a-f0-9]{64}',snapshot)):
            raise EditError('invalid', 'Invalid review snapshot')
        if offset and snapshot is None:
            raise EditError('precondition', 'Snapshot required for subsequent pages')
        with self.work() as work:
            work.edits.authorize(actor, project_id, 'review')
            document = work.document(project_id, document_id)
            total, version = work.snapshot(document)
            if snapshot is not None and snapshot != version:
                raise EditError('conflict', 'Review changed; reload the document')
            rows = work.page(document, project_id, limit, offset)
        for row in rows:
            row['is_translated'] = bool(row['target'])
            row['has_target'] = bool(row['has_target'])
            row['is_locked'] = bool(row['is_locked'])
        return dict(success=True, project_id=project_id, document_id=document_id,
                    filename=document['file_key'], data=rows, snapshot=version, total=total,
                    next_offset=offset+len(rows) if offset+len(rows)<total else None)
