"""Atomic entry/revision/history/TM writes and durable delivery receipts."""
import json
from uuid import uuid4
from scriptneko.services.edits import EditError
from scriptneko.services.guest_policy import guest_authority
from .languages import language_pair
from .sqlite import UnitOfWork
from .package_people import clear_attribution


ENTRY_SELECT = '''SELECT e.*, p.id AS project_id, p.folder AS folder, d.file_key
    FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
    JOIN projects p ON p.id=d.project_id
    WHERE p.metadata IS NOT NULL'''


def effective_roles(connection, user_id, project_id):
    roles = [row[0] for row in connection.execute(
        'SELECT role FROM translator_user_project_roles WHERE user_id=? AND project_id=?', (user_id, project_id))]
    if not roles:
        roles = [row[0] for row in connection.execute('SELECT role FROM translator_user_roles WHERE user_id=?', (user_id,))]
    return roles


class EditsRepository:
    def __init__(self, connection):
        self.conn = connection

    def roles(self, user_id, project_id):
        """Project roles override global roles; shared by editor context and writes."""
        return effective_roles(self.conn, user_id, project_id)

    def authorize(self, actor, project_id, surface, *, module='surface'):
        project = self.conn.execute('SELECT folder,metadata FROM projects WHERE id=? AND metadata IS NOT NULL', (project_id,)).fetchone()
        if not project:
            raise EditError('not_found', 'Project not found')
        settings = json.loads(project['metadata'])
        user = None
        if actor.user_id is not None:
            user = self.conn.execute('SELECT id,role,is_active FROM translator_users WHERE id=?', (actor.user_id,)).fetchone()
            if not user or not user['is_active']:
                raise EditError('forbidden', 'Active account required')
        admin = bool(user and user['role'] == 'admin')
        if surface in {'bulk', 'copy', 'ai'} and not admin:
            raise EditError('forbidden', 'Administrator required')
        member = user and self.conn.execute('SELECT 1 FROM translator_project_access WHERE user_id=? AND project_id=?', (actor.user_id, project_id)).fetchone()
        if not admin and not member:
            authority = guest_authority(project_id, settings, actor.guest_stamp)
            if (surface in {'native', 'review', 'ai', 'mcp'} or not actor.guest_key
                    or not authority or (authority == 'link' and surface != 'editor')):
                raise EditError('forbidden', 'Project access denied')
        if module == 'surface':
            module = {'tasks': 'tasks', 'chat': 'chat', 'characters': 'characters',
                      'glossary': 'glossary', 'notes': 'notes'}.get(surface, 'dialogues')
        if module is not None:
            from scriptneko.domain.module_access import require_module
            require_module(self.conn, actor.user_id, project_id, module, metadata=settings)
            if surface == 'ai':
                require_module(self.conn, actor.user_id, project_id, 'translation', metadata=settings)
        from scriptneko.services.file_workflow import max_status
        roles = self.roles(actor.user_id, project_id) if member else []
        # A verified dialogue guest authority is explicit edit permission.
        # Membership and graphics roles alone only permit reading dialogue data.
        ceiling = max_status(roles, admin) if member or admin else 1
        return {'admin': admin, 'max_status': ceiling}

    def entry(self, entry_id):
        row = self.conn.execute(ENTRY_SELECT + ' AND e.id=?', (entry_id,)).fetchone()
        return dict(row) if row else None

    def batch_entries(self, project_id, max_entries, max_characters, *, document_id=None, entry_status=None):
        scope = """ FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
                    JOIN projects p ON p.id=d.project_id
                    WHERE p.id=? AND p.metadata IS NOT NULL"""
        parameters = [project_id]
        if document_id is not None:
            if not self.conn.execute('SELECT 1 FROM documents WHERE id=? AND project_id=?', (document_id, project_id)).fetchone():
                raise EditError('not_found', 'Document not found in project')
            scope += ' AND d.id=?'
            parameters.append(document_id)
        if entry_status is not None:
            scope += ' AND e.entry_status=?'
            parameters.append(entry_status)
        size = self.conn.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(CAST(COALESCE(e.target_text,'') AS BLOB))+LENGTH(CAST(COALESCE(e.source_text,'') AS BLOB))),0)" + scope,
                                 parameters).fetchone()
        if size[0] > max_entries or size[1] > max_characters * 4:
            raise EditError('too_large', 'Project exceeds the batch preview limit')
        query = "SELECT e.id,e.source_text,e.target_text,d.file_key,e.unit_id,e.is_locked,e.revision,e.document_id" + scope + ' ORDER BY e.id'
        # SQLite LENGTH(text) stops at NUL. Bound UTF-8 bytes before loading,
        # then count actual characters to preserve the public Unicode limit.
        rows = [dict(row) for row in self.conn.execute(query, parameters)]
        if sum(len(row['source_text'] or '') + len(row['target_text'] or '') for row in rows) > max_characters:
            raise EditError('too_large', 'Project exceeds the batch preview limit')
        return rows

    def receipt(self, actor_key, operation_id):
        row = self.conn.execute('SELECT fingerprint,result FROM edit_operations WHERE actor_key=? AND operation_id=?', (actor_key, operation_id)).fetchone()
        return {'fingerprint': row['fingerprint'], 'result': json.loads(row['result'])} if row else None

    def save(self, entry, changes, actor, operation_id, ip, surface):
        changed = {k: v for k, v in changes.items() if (entry.get(k) or '' if k == 'lock_note' else entry.get(k)) != v}
        if not changed:
            return entry
        clear_attribution(self.conn, 'translator_editor_entries', entry['id'], 'last_edited_by')
        revision = entry['revision'] + 1
        columns = ','.join(f'{key}=?' for key in changed)
        self.conn.execute(f'''UPDATE translator_editor_entries SET {columns},revision=?,last_edited_by=?,
            last_edited_ip=?,last_modified=CURRENT_TIMESTAMP WHERE id=? AND revision=?''',
            (*changed.values(), revision, actor.user_id, ip, entry['id'], entry['revision']))
        updated = self.entry(entry['id'])
        self.history(entry, updated, changes, actor, operation_id, ip)
        pair = language_pair(self.conn, entry['project_id'])
        if 'target_text' in changed:
            self.memory(entry, updated, actor, pair)
        event = {'event_id': uuid4().hex,
                 'project_id': entry['project_id'], 'document_id': entry['document_id'],
                 'entry_id': entry['id'], 'source': updated.get('source_text') or '',
                 'text': updated.get('target_text') or '', 'changes': changes,
                 'user_id': actor.user_id, 'surface': surface, 'operation_id': operation_id,
                 'revision': revision, 'entry': updated}
        event.update(source_locale=pair.source, target_locale=pair.target)
        self.outbox(event)
        return updated

    def history(self, before, after, changes, actor, operation_id, ip):
        self.conn.execute('''INSERT INTO translator_editor_history
            (entry_id,user_id,ip_address,old_text,new_text,revision,operation_id,changes,old_source_text,new_source_text) VALUES (?,?,?,?,?,?,?,?,?,?)''',
            (before['id'], actor.user_id, ip, before['target_text'], after['target_text'], after['revision'], operation_id, json.dumps(changes), before['source_text'], after['source_text']))
        # ReviewDiscussion reads this historical translation projection. Same transaction.
        if 'target_text' in changes:
            self.conn.execute('''INSERT INTO translator_edit_history(document_id,unit_id,user_id,old_text,new_text,ip_address)
                VALUES (?,?,?,?,?,?)''', (before['document_id'], before['unit_id'], actor.user_id,
                                        before['target_text'], after['target_text'], ip))

    def memory(self, before, after, actor, pair):
        source, target = after.get('source_text') or '', after.get('target_text') or ''
        if source.strip() and target.strip() and source != target:
            self.conn.execute('''INSERT INTO translator_translation_memory(project_id,source_text,target_text,created_by,source_locale,target_locale)
                VALUES (?,?,?,?,?,?) ON CONFLICT(project_id,source_locale,target_locale,source_text) DO UPDATE SET target_text=excluded.target_text,
                usage_count=usage_count+1,last_used_at=CURRENT_TIMESTAMP''', (after['project_id'], source, target, actor.user_id, pair.source, pair.target))
        elif source:
            self.conn.execute('''DELETE FROM translator_translation_memory WHERE project_id=? AND source_text=? AND target_text=? AND source_locale=? AND target_locale=?
                AND NOT EXISTS (SELECT 1 FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
                    WHERE d.project_id=? AND e.source_text=? AND e.target_text=? AND e.id!=?)''',
                (after['project_id'], source, before.get('target_text'), pair.source, pair.target, after['project_id'], source, before.get('target_text'), after['id']))

    def outbox(self, event):
        self.conn.execute('INSERT INTO edit_outbox(id,project_id,payload) VALUES (?,?,?)', (event['event_id'], event['project_id'], json.dumps(event)))

    def record_operation(self, actor_key, operation_id, fingerprint, result):
        self.conn.execute('INSERT INTO edit_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                          (actor_key, operation_id, fingerprint, json.dumps(result)))


class EditUnitOfWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.edits = EditsRepository(self.connection)
        return self
