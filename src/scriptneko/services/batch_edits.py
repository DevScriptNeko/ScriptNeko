"""Read-only plans and atomic application of explicit project edit batches."""
from .edits import Edit, EditError

MAX_ENTRIES = 100000
MAX_CHARACTERS = 8000000
MAX_CHANGES = 10000


class BatchEdits:
    def __init__(self, unit_of_work, edits, replace):
        self.unit_of_work, self.edits, self.replace = unit_of_work, edits, replace

    def scope(self, actor, project_id, kind):
        self.edits.validate_actor(actor)
        if not isinstance(project_id, str) or not 1 <= len(project_id) <= 128:
            raise EditError('invalid', 'Project ID required')
        self.text(project_id, 128)
        if kind not in ('replace', 'copy-source'):
            raise EditError('invalid', 'Unknown batch kind')
        return 'bulk' if kind == 'replace' else 'copy'

    @staticmethod
    def text(value, limit):
        if not isinstance(value, str) or len(value) > limit:
            raise EditError('invalid', 'Invalid text or length')
        try:
            value.encode('utf-8')
        except UnicodeEncodeError as error:
            raise EditError('invalid', 'Text must contain valid Unicode') from error

    def preview(self, actor, project_id, kind, body):
        surface = self.scope(actor, project_id, kind)
        fields = {'find_text', 'replace_with_text', 'case_sensitive', 'whole_word', 'use_regex'} if kind == 'replace' else {'only_empty'}
        optional = {'document_id', 'entry_status'} if kind == 'replace' else set()
        if not isinstance(body, dict) or not fields <= set(body) or set(body) - fields - optional:
            raise EditError('invalid', 'Supply the required preview fields and supported filters')
        document_id, entry_status = body.get('document_id'), body.get('entry_status')
        if 'document_id' in body:
            self.text(document_id, 128)
            if not document_id:
                raise EditError('invalid', 'Document ID must not be empty')
        if 'entry_status' in body and (not isinstance(entry_status, str) or entry_status not in {'untranslated', 'translated', 'edited', 'approved'}):
            raise EditError('invalid', 'Unknown entry status')
        if any(type(body[key]) is not bool for key in fields - {'find_text', 'replace_with_text'}):
            raise EditError('invalid', 'Options must be boolean')
        if kind == 'replace':
            self.text(body['find_text'], 2000)
            self.text(body['replace_with_text'], 10000)
            if not body['find_text']:
                raise EditError('invalid', 'Find text is required')
        with self.unit_of_work() as work:
            work.edits.authorize(actor, project_id, surface)
            rows = work.edits.batch_entries(project_id, MAX_ENTRIES, MAX_CHARACTERS,
                                           document_id=document_id, entry_status=entry_status)
        if kind == 'replace':
            replacements = self.replace([row.get('target_text') or '' for row in rows], {key:body[key] for key in fields})
        else:
            replacements = [row['source_text'] if row.get('source_text') and not row['is_locked']
                            and (not body['only_empty'] or not row.get('target_text'))
                            else row.get('target_text') or '' for row in rows]
        planned = []
        for row, target in zip(rows, replacements, strict=True):
            if len(target) > 1000000:
                raise EditError('too_large', 'An entry exceeds the batch text limit')
            if target != (row.get('target_text') or ''):
                planned.append({'id':row['id'], 'document_id':row['document_id'],
                                'expected_revision':row['revision'], 'new_text':target,
                                'file_key':row['file_key'], 'unit_id':row['unit_id'],
                                'old_text':row.get('target_text') or '', 'is_locked':bool(row['is_locked'])})
        if len(planned) > MAX_CHANGES or sum(len(row['new_text']) for row in planned) > MAX_CHARACTERS:
            raise EditError('too_large', 'Too many changes in one plan')
        # Computation runs outside SQLite; revoked access cannot retrieve its result.
        with self.unit_of_work() as work:
            work.edits.authorize(actor, project_id, surface)
        fields = ('id', 'document_id', 'expected_revision', 'new_text')
        return {'success':True, 'project_id':project_id, 'kind':kind, 'count':len(planned),
                'edits':[{key:row[key] for key in fields} for row in planned], 'preview':planned[:20]}

    def apply(self, actor, project_id, kind, body, *, ip=''):
        surface = self.scope(actor, project_id, kind)
        if not isinstance(body, dict) or set(body) != {'edits', 'operation_id'}:
            raise EditError('invalid', 'edits and operation_id required')
        rows = body['edits']
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_CHANGES:
            raise EditError('invalid', 'Supply 1-10000 planned edits')
        edits = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != {'id', 'document_id', 'expected_revision', 'new_text'}:
                raise EditError('invalid', 'Invalid edit plan fields')
            self.text(row['new_text'], 1000000)
            edits.append(Edit(project_id, row['document_id'], row['id'], row['expected_revision'], {'target_text':row['new_text']}))
        if sum(len(row['new_text']) for row in rows) > MAX_CHARACTERS:
            raise EditError('too_large', 'Plan text exceeds the batch limit')
        result = self.edits.apply(actor, edits, body['operation_id'], surface=surface, ip=ip)
        return result | {'count':len(edits)}
