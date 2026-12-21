"""Bounded canonical review reads in one SQLite snapshot, without disk I/O."""
from hashlib import sha256
import json
from .edits import EditUnitOfWork
from scriptneko.services.edits import EditError

from scriptneko.services.review_documents import MAX_ENTRIES, MAX_TEXT_BYTES


class ReviewDocumentsWork(EditUnitOfWork):
    def document(self, project_id, document_id):
        row = self.connection.execute('''SELECT d.id,d.file_key,p.folder FROM documents d
            JOIN projects p ON p.id=d.project_id WHERE d.id=? AND p.id=? AND p.metadata IS NOT NULL''',
            (document_id, project_id)).fetchone()
        if not row:
            raise EditError('not_found', 'Document not found in project')
        return row

    def size(self, document):
        args = (document['id'],)
        size = self.connection.execute('''SELECT COUNT(*),COALESCE(SUM(
            LENGTH(CAST(COALESCE(source_text,'') AS BLOB))+LENGTH(CAST(COALESCE(target_text,'') AS BLOB))+
            LENGTH(CAST(COALESCE(speaker,'') AS BLOB))+LENGTH(CAST(unit_id AS BLOB))),0)
            FROM translator_editor_entries WHERE document_id=?''', args).fetchone()
        if size[0] > MAX_ENTRIES or size[1] > MAX_TEXT_BYTES:
            raise EditError('too_large', 'Review supports up to 10000 entries and 16 MiB of text per document')
        return size[0], size[1]

    def snapshot(self, document):
        total, _ = self.size(document)
        args = (document['id'],)
        digest = sha256(document['id'].encode())
        for row in self.connection.execute('''SELECT id,revision,unit_order,unit_id,speaker
            FROM translator_editor_entries WHERE document_id=? ORDER BY unit_order,id''', args):
            digest.update(json.dumps(list(row),ensure_ascii=True,separators=(',', ':')).encode())
        return total, digest.hexdigest()

    def page(self, document, project_id, limit, offset):
        return [dict(row) for row in self.connection.execute('''SELECT unit_id AS id,id AS entry_id,
            ? AS project_id,? AS document_id,revision,COALESCE(speaker,'') AS speaker,
            COALESCE(source_text,'') AS source,COALESCE(target_text,'') AS target,
            target_text IS NOT NULL AS has_target,is_locked
            FROM translator_editor_entries WHERE document_id=?
            ORDER BY unit_order,id LIMIT ? OFFSET ?''',
            (project_id,document['id'],document['id'],limit,offset))]
