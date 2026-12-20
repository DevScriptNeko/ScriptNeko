"""Bound SQL repositories for dialogue tags and durable command receipts."""
import json
import sqlite3
from uuid import uuid4

from scriptneko.services.edits import EditError

from .edits import EditUnitOfWork
from .projects import ProjectsRepository
from .package_people import clear_attribution


TAG = ('id', 'project_id', 'name', 'color', 'revision', 'created_at', 'updated_at')
ENTRY = ('id', 'document_id', 'file_key', 'unit_id', 'speaker', 'source_text',
         'target_text', 'revision', 'is_locked', 'entry_status', 'source_truncated', 'target_truncated')


class DialogueTagsRepository:
    def __init__(self, connection):
        self.conn = connection

    def tag(self, project_id, tag_id):
        row = self.conn.execute('SELECT * FROM dialogue_tags WHERE project_id=? AND id=?',
                                (project_id, tag_id)).fetchone()
        return dict(row) if row else None

    def names(self, project_id, query, limit, offset):
        # instr compares a literal normalized prefix: %, _ and quotes are text.
        clause = " WHERE t.project_id=? AND (?='' OR instr(t.name_key,?)=1)"
        args = (project_id, query, query)
        total = self.conn.execute('SELECT COUNT(*) FROM dialogue_tags t' + clause, args).fetchone()[0]
        rows = self.conn.execute('SELECT t.*, (SELECT COUNT(*) FROM dialogue_entry_tags a '
            'JOIN translator_editor_entries e ON e.id=a.entry_id JOIN documents d ON d.id=e.document_id '
            'WHERE a.tag_id=t.id AND d.project_id=t.project_id) AS entry_count FROM dialogue_tags t' +
            clause + ' ORDER BY t.name_key,t.id LIMIT ? OFFSET ?', (*args, limit, offset))
        return [self.public(dict(row)) for row in rows], total

    @staticmethod
    def public(row):
        return {key: row[key] for key in (*TAG, 'entry_count') if key in row}

    def state(self, project_id, entry_id):
        revision = self.conn.execute('SELECT revision FROM dialogue_tag_states WHERE entry_id=?', (entry_id,)).fetchone()
        rows = self.conn.execute('SELECT t.*,a.source FROM dialogue_entry_tags a JOIN dialogue_tags t '
            'ON t.id=a.tag_id WHERE a.entry_id=? AND t.project_id=? ORDER BY t.name_key,t.id', (entry_id, project_id))
        return dict(revision=revision[0] if revision else 0,
                    tags=[self.public(dict(row)) | {'source': row['source']} for row in rows])

    def receipt(self, actor_key, operation_id):
        row = self.conn.execute('SELECT fingerprint,result FROM dialogue_tag_operations WHERE actor_key=? AND operation_id=?',
                                (actor_key, operation_id)).fetchone()
        return dict(fingerprint=row['fingerprint'], result=json.loads(row['result'])) if row else None

    def record(self, actor_key, operation_id, fingerprint, result):
        self.conn.execute('INSERT INTO dialogue_tag_operations VALUES (?,?,?,?)',
            (actor_key, operation_id, fingerprint, json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))))

    def clear_author(self, tag_id):
        clear_attribution(self.conn, 'dialogue_tags', tag_id, 'updated_by')

    def count(self, project_id):
        return self.conn.execute('SELECT COUNT(*) FROM dialogue_tags WHERE project_id=?', (project_id,)).fetchone()[0]

    def create(self, project_id, tag_id, name, color, actor_id, now):
        try:
            self.conn.execute('INSERT INTO dialogue_tags(id,project_id,name,name_key,color,revision,created_by,updated_by,created_at,updated_at) VALUES (?,?,?,?,?,0,?,?,?,?)',
                (tag_id, project_id, name, name.casefold(), color, actor_id, actor_id, now, now))
        except sqlite3.IntegrityError:
            raise EditError('conflict', 'A tag with this name already exists') from None

    def update(self, tag_id, name, color, revision, actor_id, now):
        self.clear_author(tag_id)
        try:
            cursor = self.conn.execute('UPDATE dialogue_tags SET name=?,name_key=?,color=?,revision=revision+1,'
                'updated_by=?,updated_at=? WHERE id=? AND revision=?',
                (name, name.casefold(), color, actor_id, now, tag_id, revision))
        except sqlite3.IntegrityError:
            raise EditError('conflict', 'A tag with this name already exists') from None
        if cursor.rowcount != 1:
            raise EditError('conflict', 'Tag changed; reload it before saving')

    def replace(self, project_id, document_id, entry_id, old_ids, tag_ids, revision, actor_id, source, now):
        if old_ids == tag_ids:
            return
        self.conn.execute('INSERT INTO dialogue_tag_states(entry_id,revision) VALUES (?,?) ON CONFLICT(entry_id) '
            'DO UPDATE SET revision=excluded.revision', (entry_id, revision + 1))
        for tag_id in old_ids - tag_ids:
            self.conn.execute('DELETE FROM dialogue_entry_tags WHERE entry_id=? AND tag_id=?', (entry_id, tag_id))
        for tag_id in tag_ids - old_ids:
            self.conn.execute('INSERT INTO dialogue_entry_tags(id,entry_id,tag_id,assigned_by,source,created_at) VALUES (?,?,?,?,?,?)',
                (uuid4().hex, entry_id, tag_id, actor_id, source, now))
        self.conn.execute('INSERT INTO dialogue_tag_history(id,project_id,document_id,entry_id,actor_id,source,revision,before_tags,after_tags,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
            (uuid4().hex, project_id, document_id, entry_id, actor_id, source, revision + 1,
             json.dumps(sorted(old_ids)), json.dumps(sorted(tag_ids)), now))

    def entries(self, project_id, tag_id, query, limit, offset):
        scope = ''' FROM dialogue_entry_tags a JOIN dialogue_tags t ON t.id=a.tag_id
            JOIN translator_editor_entries e ON e.id=a.entry_id JOIN documents d ON d.id=e.document_id
            WHERE t.id=? AND t.project_id=? AND d.project_id=?
              AND (?='' OR instr(storage_key(coalesce(e.source_text,'')),storage_key(?))>0
                        OR instr(storage_key(coalesce(e.target_text,'')),storage_key(?))>0)'''
        args = (tag_id, project_id, project_id, query, query, query)
        total = self.conn.execute('SELECT COUNT(*)' + scope, args).fetchone()[0]
        rows = self.conn.execute('SELECT e.id,e.document_id,d.file_key,e.unit_id,e.speaker,'
                                'substr(e.source_text,1,500) AS source_text,substr(e.target_text,1,500) AS target_text,'
                                '(length(e.source_text)>500) AS source_truncated,(length(e.target_text)>500) AS target_truncated,'
                                'e.revision,e.is_locked,e.entry_status' + scope + ' ORDER BY d.file_key,e.unit_order,e.id LIMIT ? OFFSET ?',
                                (*args, limit, offset))
        result = [{key: row[key] for key in ENTRY} for row in rows]
        for value in result:
            value['source_truncated'] = bool(value['source_truncated'])
            value['target_truncated'] = bool(value['target_truncated'])
        return result, total


class DialogueTagsWork(EditUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        self.tags = DialogueTagsRepository(self.connection)
        return self
