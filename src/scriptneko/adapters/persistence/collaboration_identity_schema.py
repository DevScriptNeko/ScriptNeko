"""V29 collaboration identities and immutable historical target/path evidence.

Only exact catalog relations are migrated. Missing historical targets detach
their live references; their original IDs and labels remain in private JSON.
The caller owns the isolated FK-safe transaction, backup and offline lease.
"""
from functools import lru_cache
import json

from .project_identity_migration import _hash, _identifier, _issue, _relative_key, _sql_signature
from .sqlite import connect

TASKS = 'translator_tasks'
NOTIFICATIONS = 'translator_editor_notifications'
GROUPS = 'translator_chat_groups'
OUTBOX = 'chat_outbox'
ATTACHMENTS = 'translator_editor_attachments'
OPERATIONS = 'attachment_operations'
CLEANUP = 'attachment_cleanup'
TABLES = (TASKS, NOTIFICATIONS, GROUPS, OUTBOX, ATTACHMENTS, OPERATIONS, CLEANUP)
SNAPSHOT_KEYS = {'version', 'project_id', 'folder', 'document_id', 'entry_id', 'file_key', 'unit_id'}
TABLE_SQL = {
    TASKS: '''CREATE TABLE translator_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        title TEXT NOT NULL, body TEXT,
        status TEXT NOT NULL DEFAULT 'todo' CHECK(status IN ('todo','in_progress','resolved')),
        category TEXT DEFAULT 'other',
        assigned_to INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        assign_everyone INTEGER NOT NULL DEFAULT 0,
        document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
        entry_id INTEGER REFERENCES translator_editor_entries(id) ON DELETE SET NULL,
        created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        revision INTEGER NOT NULL DEFAULT 0,
        context_snapshot TEXT NOT NULL CHECK(json_valid(context_snapshot)),
        CHECK(entry_id IS NULL OR document_id IS NOT NULL))''',
    NOTIFICATIONS: '''CREATE TABLE translator_editor_notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
        entry_id INTEGER REFERENCES translator_editor_entries(id) ON DELETE SET NULL,
        from_user_id INTEGER, from_username TEXT, message TEXT NOT NULL,
        is_read INTEGER DEFAULT 0, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        task_id INTEGER REFERENCES translator_tasks(id) ON DELETE SET NULL,
        target_kind TEXT NOT NULL CHECK(target_kind IN ('task','entry','none','chat')),
        context_snapshot TEXT NOT NULL CHECK(json_valid(context_snapshot)),
        CHECK(entry_id IS NULL OR document_id IS NOT NULL))''',
    GROUPS: '''CREATE TABLE translator_chat_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        name TEXT NOT NULL, created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP, revision INTEGER NOT NULL DEFAULT 0)''',
    OUTBOX: '''CREATE TABLE chat_outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        recipient_id INTEGER NOT NULL, event TEXT NOT NULL, payload TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0)''',
    ATTACHMENTS: '''CREATE TABLE translator_editor_attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id INTEGER NOT NULL REFERENCES translator_editor_entries(id) ON DELETE CASCADE,
        document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
        filename TEXT NOT NULL, user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP)''',
    OPERATIONS: '''CREATE TABLE attachment_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        entry_id INTEGER NOT NULL, target_document_id TEXT,
        storage_folder TEXT NOT NULL, file_key TEXT NOT NULL, filename TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('upload','delete')),
        state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','complete','expired')), result TEXT,
        created_at REAL NOT NULL, event_pending INTEGER NOT NULL DEFAULT 0,
        next_attempt REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(actor_key,operation_id))''',
    CLEANUP: '''CREATE TABLE attachment_cleanup (
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        storage_folder TEXT NOT NULL, entry_id INTEGER NOT NULL, filename TEXT NOT NULL,
        next_attempt REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(project_id,entry_id,filename))''',
}
INDEX_SQL = {
    'idx_tasks_project': 'CREATE INDEX idx_tasks_project ON translator_tasks(project_id,status)',
    'idx_notif_user': 'CREATE INDEX idx_notif_user ON translator_editor_notifications(user_id,is_read)',
    'idx_chatgrp_project': 'CREATE INDEX idx_chatgrp_project ON translator_chat_groups(project_id)',
    'chat_outbox_pending': 'CREATE INDEX chat_outbox_pending ON chat_outbox(next_attempt,id)',
    'idx_attach_entry': 'CREATE INDEX idx_attach_entry ON translator_editor_attachments(entry_id)',
    'idx_attach_document': 'CREATE INDEX idx_attach_document ON translator_editor_attachments(document_id)',
    'attachment_operations_pending': 'CREATE INDEX attachment_operations_pending ON attachment_operations(state,created_at)',
    'attachment_events_pending': 'CREATE INDEX attachment_events_pending ON attachment_operations(event_pending,next_attempt)',
}


def _snapshot_invalid(*, notification=False):
    keys = SNAPSHOT_KEYS | ({'task_id'} if notification else set())
    allowed = ','.join("'" + key + "'" for key in sorted(keys))
    return f'''json_type(NEW.context_snapshot) IS NOT 'object'
        OR (SELECT COUNT(*) FROM json_each(NEW.context_snapshot))!={len(keys)}
        OR (SELECT COUNT(DISTINCT key) FROM json_each(NEW.context_snapshot))!={len(keys)}
        OR EXISTS(SELECT 1 FROM json_each(NEW.context_snapshot) WHERE key NOT IN ({allowed}))
        OR json_type(NEW.context_snapshot,'$.version') IS NOT 'integer'
        OR json_extract(NEW.context_snapshot,'$.version') IS NOT 1
        OR json_extract(NEW.context_snapshot,'$.project_id') IS NOT NEW.project_id
        OR json_type(NEW.context_snapshot,'$.folder') IS NOT 'text'
        OR (json_type(NEW.context_snapshot,'$.document_id') IS NOT 'text' AND json_type(NEW.context_snapshot,'$.document_id') IS NOT 'null')
        OR (json_type(NEW.context_snapshot,'$.file_key') IS NOT 'text' AND json_type(NEW.context_snapshot,'$.file_key') IS NOT 'null')
        OR (json_type(NEW.context_snapshot,'$.unit_id') IS NOT 'text' AND json_type(NEW.context_snapshot,'$.unit_id') IS NOT 'null')
        OR (json_type(NEW.context_snapshot,'$.entry_id') IS NOT 'integer' AND json_type(NEW.context_snapshot,'$.entry_id') IS NOT 'null')
        OR json_extract(NEW.context_snapshot,'$.entry_id')<1
        OR (NEW.document_id IS NOT NULL AND json_extract(NEW.context_snapshot,'$.document_id') IS NOT NEW.document_id
            ''' + ("AND NEW.target_kind!='task'" if notification else '') + ''')
        OR (NEW.entry_id IS NOT NULL AND json_extract(NEW.context_snapshot,'$.entry_id') IS NOT NEW.entry_id
            ''' + ("AND NEW.target_kind!='task'" if notification else '') + ''')
        ''' + ('''OR (json_type(NEW.context_snapshot,'$.task_id') IS NOT 'integer' AND json_type(NEW.context_snapshot,'$.task_id') IS NOT 'null')
        OR json_extract(NEW.context_snapshot,'$.task_id')<1
        OR (NEW.task_id IS NOT NULL AND json_extract(NEW.context_snapshot,'$.task_id') IS NOT NEW.task_id)
        OR (NEW.target_kind='task' AND json_type(NEW.context_snapshot,'$.task_id') IS NOT 'integer')
        OR (NEW.target_kind!='task' AND json_type(NEW.context_snapshot,'$.task_id') IS NOT 'null')''' if notification else '')


def _target_invalid(*, notification=False):
    result = '''(NEW.document_id IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM documents d WHERE d.id=NEW.document_id AND d.project_id=NEW.project_id))
        OR (NEW.entry_id IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM translator_editor_entries e WHERE e.id=NEW.entry_id AND e.document_id=NEW.document_id))'''
    if notification:
        result += ''' OR (NEW.task_id IS NOT NULL AND (NEW.target_kind!='task' OR NOT EXISTS(
            SELECT 1 FROM translator_tasks t WHERE t.id=NEW.task_id AND t.project_id=NEW.project_id)))
            OR (NEW.target_kind IN ('task','none','chat') AND (NEW.document_id IS NOT NULL OR NEW.entry_id IS NOT NULL))'''
    return result


TRIGGER_SQL = {}
for table, prefix, notification in ((TASKS, 'collaboration_task', False),
                                    (NOTIFICATIONS, 'collaboration_notification', True)):
    for action in ('INSERT', 'UPDATE'):
        immutable = ''
        if action == 'UPDATE':
            immutable = ''' OR NEW.project_id IS NOT OLD.project_id OR NEW.context_snapshot IS NOT OLD.context_snapshot
                OR (NEW.document_id IS NOT NULL AND NEW.document_id IS NOT OLD.document_id)
                OR (NEW.entry_id IS NOT NULL AND NEW.entry_id IS NOT OLD.entry_id)'''
            if notification:
                immutable += ''' OR NEW.target_kind IS NOT OLD.target_kind
                    OR (NEW.task_id IS NOT NULL AND NEW.task_id IS NOT OLD.task_id)'''
        name = prefix + '_' + action.lower()
        TRIGGER_SQL[name] = f'''CREATE TRIGGER {name} BEFORE {action} ON {table}
            WHEN ({_snapshot_invalid(notification=notification)}) OR ({_target_invalid(notification=notification)}){immutable}
            BEGIN SELECT RAISE(ABORT,'Collaboration target identity mismatch'); END'''

TRIGGER_SQL.update({
    'collaboration_document_scope_update': '''CREATE TRIGGER collaboration_document_scope_update
        BEFORE UPDATE OF project_id ON documents WHEN NEW.project_id IS NOT OLD.project_id AND (
          EXISTS(SELECT 1 FROM translator_tasks WHERE document_id=OLD.id)
          OR EXISTS(SELECT 1 FROM translator_editor_notifications WHERE document_id=OLD.id)
          OR EXISTS(SELECT 1 FROM translator_editor_attachments WHERE document_id=OLD.id)
          OR EXISTS(SELECT 1 FROM attachment_operations WHERE target_document_id=OLD.id AND state='pending'))
        BEGIN SELECT RAISE(ABORT,'Referenced collaboration document cannot change project'); END''',
    'collaboration_entry_scope_update': '''CREATE TRIGGER collaboration_entry_scope_update
        BEFORE UPDATE OF document_id ON translator_editor_entries WHEN NEW.document_id IS NOT OLD.document_id AND (
          EXISTS(SELECT 1 FROM translator_tasks WHERE entry_id=OLD.id)
          OR EXISTS(SELECT 1 FROM translator_editor_notifications WHERE entry_id=OLD.id)
          OR EXISTS(SELECT 1 FROM translator_editor_attachments WHERE entry_id=OLD.id)
          OR EXISTS(SELECT 1 FROM attachment_operations WHERE entry_id=OLD.id AND state='pending'))
        BEGIN SELECT RAISE(ABORT,'Referenced collaboration entry cannot change document'); END''',
    'attachment_file_cleanup': '''CREATE TRIGGER attachment_file_cleanup AFTER DELETE ON translator_editor_attachments
        BEGIN INSERT OR IGNORE INTO attachment_cleanup(project_id,storage_folder,entry_id,filename)
        SELECT d.project_id,p.folder,OLD.entry_id,OLD.filename FROM documents d
        JOIN projects p ON p.id=d.project_id WHERE d.id=OLD.document_id; END''',
    'attachment_operation_identity_update': '''CREATE TRIGGER attachment_operation_identity_update
        BEFORE UPDATE ON attachment_operations
        WHEN NEW.actor_key IS NOT OLD.actor_key OR NEW.operation_id IS NOT OLD.operation_id
          OR NEW.fingerprint IS NOT OLD.fingerprint OR NEW.project_id IS NOT OLD.project_id
          OR NEW.entry_id IS NOT OLD.entry_id OR NEW.target_document_id IS NOT OLD.target_document_id
          OR NEW.storage_folder IS NOT OLD.storage_folder OR NEW.file_key IS NOT OLD.file_key
          OR NEW.filename IS NOT OLD.filename OR NEW.kind IS NOT OLD.kind OR NEW.created_at IS NOT OLD.created_at
          OR (OLD.state!='pending' AND (NEW.state IS NOT OLD.state OR NEW.result IS NOT OLD.result))
        BEGIN SELECT RAISE(ABORT,'Attachment reservation identity is immutable'); END''',
    'attachment_cleanup_identity_update': '''CREATE TRIGGER attachment_cleanup_identity_update
        BEFORE UPDATE ON attachment_cleanup
        WHEN NEW.project_id IS NOT OLD.project_id OR NEW.storage_folder IS NOT OLD.storage_folder
          OR NEW.entry_id IS NOT OLD.entry_id OR NEW.filename IS NOT OLD.filename
        BEGIN SELECT RAISE(ABORT,'Attachment cleanup identity is immutable'); END''',
    'attachment_pending_entry_delete': '''CREATE TRIGGER attachment_pending_entry_delete
        BEFORE DELETE ON translator_editor_entries
        WHEN EXISTS(SELECT 1 FROM attachment_operations WHERE entry_id=OLD.id AND state='pending')
        BEGIN SELECT RAISE(ABORT,'Expire pending attachment reservations before deleting target'); END''',
    'attachment_pending_document_delete': '''CREATE TRIGGER attachment_pending_document_delete
        BEFORE DELETE ON documents
        WHEN EXISTS(SELECT 1 FROM attachment_operations WHERE target_document_id=OLD.id AND state='pending')
        BEGIN SELECT RAISE(ABORT,'Expire pending attachment reservations before deleting target'); END''',
})
for action in ('INSERT', 'UPDATE'):
    name = 'attachment_document_' + action.lower()
    TRIGGER_SQL[name] = f'''CREATE TRIGGER {name} BEFORE {action} ON translator_editor_attachments
        WHEN NOT EXISTS(SELECT 1 FROM translator_editor_entries e WHERE e.id=NEW.entry_id AND e.document_id=NEW.document_id)
        BEGIN SELECT RAISE(ABORT,'Attachment entry document mismatch'); END'''
    name = 'attachment_operation_' + action.lower()
    TRIGGER_SQL[name] = f'''CREATE TRIGGER {name} BEFORE {action} ON attachment_operations
        WHEN NEW.state='pending' AND NOT EXISTS(SELECT 1 FROM translator_editor_entries e
        JOIN documents d ON d.id=e.document_id WHERE e.id=NEW.entry_id AND d.id=NEW.target_document_id AND d.project_id=NEW.project_id)
        BEGIN SELECT RAISE(ABORT,'Pending attachment target mismatch'); END'''


@lru_cache(maxsize=1)
def _source_schema():
    """Known frozen host DDL, built once in private memory, never on source DB.

    Composing the frozen migrations avoids maintaining another handwritten
    copy of ALTER-added column placement and dependent trigger definitions.
    """
    from .migrations import MIGRATIONS
    with connect(':memory:') as conn:
        conn.execute('PRAGMA foreign_keys=OFF')
        conn.execute('BEGIN')
        conn.execute('CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at TEXT DEFAULT CURRENT_TIMESTAMP)')
        for migration in MIGRATIONS[:28]:
            migration.apply(conn, None)
            conn.execute('INSERT INTO schema_migrations(version,name) VALUES (?,?)', (migration.version, migration.name))
        return {row['name']: dict(row) for row in conn.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def collaboration_schema_issues(conn, issues, *, canonical=False):
    expected = dict(_source_schema())
    if canonical:
        for name, row in list(expected.items()):
            if row['tbl_name'] in TABLES:
                del expected[name]
        for kind, definitions in (('table', TABLE_SQL), ('index', INDEX_SQL), ('trigger', TRIGGER_SQL)):
            for name, statement in definitions.items():
                expected[name] = dict(type=kind, name=name, sql=statement)
    schema = {row['name']: dict(row) for row in conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    watched = {*TABLES, 'documents', 'translator_editor_entries',
               'translator_comments', 'translator_edit_history', 'edit_operations', 'edit_outbox',
               'translator_task_comments', 'task_reads', 'translator_chat_group_members',
               'translator_chat_group_messages', 'translator_chat_group_reads'}
    for name, row in expected.items():
        if row.get('tbl_name') in watched or name in TABLE_SQL or name in INDEX_SQL or name in TRIGGER_SQL:
            actual = schema.get(name)
            if actual is None or _sql_signature(actual['sql'] or '') != _sql_signature(row['sql'] or ''):
                _issue(issues, 'unsupported_collaboration_schema', 'schema', [name])
    for name, row in schema.items():
        known = expected.get(name)
        dependent = row['tbl_name'] in watched or row['type'] in ('trigger', 'view') and any(
            table in _sql_signature(row['sql'] or '') for table in TABLES)
        if row['type'] == 'table' and row['tbl_name'] not in watched:
            dependent |= any(fk['table'] in TABLES for fk in conn.execute('PRAGMA foreign_key_list(' + _identifier(name) + ')'))
        if dependent and (known is None or _sql_signature(row['sql'] or '') != _sql_signature(known['sql'] or '')):
            _issue(issues, 'unsupported_collaboration_dependents', 'schema', [name])


def _prepare(conn, issues, observations, *, canonical=False):
    from .document_identity_schema import _catalog
    projects, documents, folders, keys = _catalog(conn, issues)
    entries = {row['id']: dict(row) for row in conn.execute('SELECT * FROM translator_editor_entries')}
    users = {row['id'] for row in conn.execute('SELECT id FROM translator_users')}
    old = {table: [dict(row) for row in conn.execute('SELECT * FROM ' + table)] for table in TABLES}
    mapped = {table: [] for table in TABLES}

    def historical(table, row):
        _issue(observations, 'historical_target_missing', table, [row])

    def target(table, row, project_id):
        entry = entries.get(row.get('entry_id'))
        document = documents.get(entry['document_id']) if entry else None
        key, unit = row.get('file_key'), row.get('unit_id')
        if row.get('entry_id') is not None and entry is None:
            historical(table, row)
        if entry is not None:
            if document is None or document['project_id'] != project_id or key not in (None, '', document['file_key']) or unit not in (None, '', entry['unit_id']):
                _issue(issues, 'collaboration_target_mismatch', table, [row])
        elif key:
            if not _relative_key(key):
                _issue(issues, 'invalid_file_key', table, [row])
            document = documents.get(keys.get((project_id, key)))
            if document is None:
                historical(table, row)
        return document['id'] if document else None, entry['id'] if entry else None

    def snapshot(table, row, project_id, document_id):
        value = dict(version=1, project_id=project_id, folder=row['project_folder'],
                     document_id=document_id, entry_id=row.get('entry_id'),
                     file_key=row.get('file_key'), unit_id=row.get('unit_id'))
        if table == NOTIFICATIONS:
            value['task_id'] = row['task_id']
        return json.dumps(value, ensure_ascii=True, separators=(',', ':'))

    for table in TABLES:
        for record in old[table]:
            row = dict(record)
            pid = row.get('project_id') if canonical or table in (OPERATIONS, OUTBOX) else folders.get(row.get('project_folder'))
            if table == ATTACHMENTS and canonical:
                doc = documents.get(row['document_id'])
                pid = doc['project_id'] if doc else None
            if pid not in projects:
                _issue(issues, 'missing_project_identity', table, [record])
            if not canonical:
                if table in (TASKS, NOTIFICATIONS):
                    doc_id, entry_id = target(table, record, pid)
                    row['context_snapshot'] = snapshot(table, record, pid, doc_id)
                    row.update(project_id=pid, document_id=doc_id, entry_id=entry_id)
                    for field in ('project_folder', 'file_key', 'unit_id'):
                        row.pop(field)
                    if table == NOTIFICATIONS:
                        row['target_kind'] = 'chat' if record['unit_id'] == 'chat' else 'task' if record['task_id'] is not None else 'entry' if record['entry_id'] is not None else 'none'
                elif table == GROUPS:
                    row['project_id'] = pid
                    row.pop('project_folder')
                elif table == ATTACHMENTS:
                    doc_id, entry_id = target(table, record, pid)
                    if entry_id is None or doc_id is None:
                        _issue(issues, 'missing_attachment_target', table, [record])
                    row['document_id'] = doc_id
                    row.pop('project_folder')
                    row.pop('file_key')
                elif table == OPERATIONS:
                    if folders.get(row['project_folder']) != pid:
                        _issue(issues, 'attachment_project_mismatch', table, [record])
                    entry = entries.get(row['entry_id'])
                    doc = documents.get(entry['document_id']) if entry else documents.get(keys.get((pid, row['file_key'])))
                    row['target_document_id'] = doc['id'] if doc else None
                    row['storage_folder'] = row.pop('project_folder')
                elif table == CLEANUP:
                    row['project_id'] = pid
                    row['storage_folder'] = row.pop('project_folder')
            if table in (TASKS, NOTIFICATIONS):
                try:
                    value = json.loads(row['context_snapshot'])
                    expected_keys = SNAPSHOT_KEYS | ({'task_id'} if table == NOTIFICATIONS else set())
                    if not isinstance(value, dict) or set(value) != expected_keys or type(value['version']) is not int or value['version'] != 1 or value['project_id'] != pid or not _relative_key(value['folder']) or '/' in value['folder']:
                        raise ValueError()
                    if any(value[field] is not None and not isinstance(value[field], str) for field in ('document_id', 'file_key', 'unit_id')):
                        raise ValueError()
                    if value['entry_id'] is not None and (type(value['entry_id']) is not int or value['entry_id'] < 1):
                        raise ValueError()
                    if table == NOTIFICATIONS and (value['task_id'] is not None and (type(value['task_id']) is not int or value['task_id'] < 1)
                                                  or (row['target_kind'] == 'task') != (value['task_id'] is not None)
                                                  or row['task_id'] is not None and row['task_id'] != value['task_id']):
                        raise ValueError()
                    if value['file_key'] not in (None, '') and not _relative_key(value['file_key']):
                        raise ValueError()
                    original_document = documents.get(value['document_id'])
                    original_entry = entries.get(value['entry_id'])
                    if original_document is not None and original_document['project_id'] != pid:
                        raise ValueError()
                    if original_entry is not None and documents[original_entry['document_id']]['project_id'] != pid:
                        raise ValueError()
                    if (table != NOTIFICATIONS or row['target_kind'] != 'task') and any(row[field] is not None and row[field] != value[field] for field in ('document_id', 'entry_id')):
                        raise ValueError()
                except (ValueError, TypeError, KeyError, RecursionError):
                    _issue(issues, 'invalid_collaboration_snapshot', table, [record])
                doc, entry = documents.get(row['document_id']), entries.get(row['entry_id'])
                if row['document_id'] is not None and (doc is None or doc['project_id'] != pid) or row['entry_id'] is not None and (entry is None or entry['document_id'] != row['document_id']):
                    _issue(issues, 'collaboration_target_mismatch', table, [record])
            if table in (OPERATIONS, CLEANUP):
                if not _relative_key(row['storage_folder']) or '/' in row['storage_folder'] or not _relative_key(row['filename']) or '/' in row['filename'] or type(row['entry_id']) is not int or row['entry_id'] < 1:
                    _issue(issues, 'invalid_attachment_provenance', table, [record])
                if table == OPERATIONS:
                    if row['kind'] not in ('upload', 'delete') or row['state'] not in ('pending', 'complete', 'expired'):
                        _issue(issues, 'invalid_attachment_state', table, [record])
                    if not _relative_key(row['file_key']):
                        _issue(issues, 'invalid_attachment_provenance', table, [record])
                    entry, doc = entries.get(row['entry_id']), documents.get(row['target_document_id'])
                    if doc is not None and doc['project_id'] != pid:
                        _issue(issues, 'attachment_target_mismatch', table, [record])
                    if row['state'] == 'pending' and (entry is None or doc is None or entry['document_id'] != doc['id'] or doc['project_id'] != pid):
                        _issue(issues, 'pending_attachment_target_mismatch', table, [record])
                    elif row['state'] in ('complete', 'expired') and entry is None:
                        historical(table, record)
                    elif entry is not None and (doc is None or doc['project_id'] != pid or entry['document_id'] != doc['id']):
                        _issue(issues, 'attachment_target_mismatch', table, [record])
            if table == ATTACHMENTS and canonical:
                entry = entries.get(row['entry_id'])
                if entry is None or entry['document_id'] != row['document_id']:
                    _issue(issues, 'attachment_target_mismatch', table, [record])
            author_fields = {TASKS: ('assigned_to', 'created_by'), NOTIFICATIONS: ('user_id',),
                             GROUPS: ('created_by',), ATTACHMENTS: ('user_id',)}.get(table, ())
            if any(row[field] is not None and row[field] not in users for field in author_fields):
                _issue(issues, 'missing_collaboration_user', table, [record])
            mapped[table].append(row)
    tasks = {row['id']: row for row in mapped[TASKS]}
    for row in mapped[NOTIFICATIONS]:
        kind = row['target_kind']
        task = tasks.get(row['task_id'])
        if kind == 'task':
            if task is None:
                if not canonical:
                    row.update(task_id=None, document_id=None, entry_id=None)
                elif any(row[field] is not None for field in ('task_id', 'document_id', 'entry_id')):
                    _issue(issues, 'collaboration_target_mismatch', NOTIFICATIONS, [row])
                historical(NOTIFICATIONS, row)
            elif task['project_id'] != row['project_id'] or (not canonical and any(row[field] is not None and row[field] != task[field] for field in ('document_id', 'entry_id'))):
                _issue(issues, 'collaboration_target_mismatch', NOTIFICATIONS, [row])
            elif not canonical:
                # A task owns its live context. Do not duplicate nullable child
                # relations, whose FK detach order otherwise conflicts on DELETE.
                row.update(document_id=None, entry_id=None)
            elif row['document_id'] is not None or row['entry_id'] is not None:
                _issue(issues, 'collaboration_target_mismatch', NOTIFICATIONS, [row])
        elif kind in ('none', 'chat'):
            if not canonical:
                row.update(task_id=None, document_id=None, entry_id=None)
            elif any(row[field] is not None for field in ('task_id', 'document_id', 'entry_id')):
                _issue(issues, 'collaboration_target_mismatch', NOTIFICATIONS, [row])
        elif kind != 'entry' or row['task_id'] is not None:
            _issue(issues, 'invalid_notification_target_kind', NOTIFICATIONS, [row])
    return mapped


def _chat_receipts(conn, issues, *, canonical=False):
    folders = {row['folder']: row['id'] for row in conn.execute('SELECT id,folder FROM projects')}
    result = []
    for record in conn.execute('SELECT * FROM chat_operations'):
        row = dict(record)
        try:
            value = json.loads(row['result'])
            if not isinstance(value, dict):
                raise ValueError()
            group = value.get('group')
            if group is not None:
                if not isinstance(group, dict):
                    raise ValueError()
                if not canonical:
                    pid = folders.get(group.get('project_folder'))
                    if pid is None or 'project_id' in group:
                        raise ValueError()
                    group['project_id'] = pid
                    del group['project_folder']
                    row['result'] = json.dumps(value, ensure_ascii=True, separators=(',', ':'))
                elif 'project_folder' in group or group.get('project_id') not in folders.values():
                    raise ValueError()
        except (ValueError, TypeError, RecursionError):
            _issue(issues, 'unsupported_chat_receipt', 'chat_operations', [record])
        result.append(row)
    return result


def collaboration_identity_preflight(conn, *, canonical=False):
    from .migrations import MIGRATIONS
    issues, observations = [], []
    version = 29 if canonical else 28
    ledger = [tuple(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
    if ledger != [(m.version, m.name) for m in MIGRATIONS[:version]]:
        _issue(issues, 'unsupported_ledger', 'schema_migrations', count=1)
    collaboration_schema_issues(conn, issues, canonical=canonical)
    report = dict(version=1, module='collaboration_identity', source_schema=version,
                  ready=False, blockers=issues, observations=observations, invariants={})
    if any(issue['code'] == 'unsupported_collaboration_schema' for issue in issues):
        return report
    mapped = _prepare(conn, issues, observations, canonical=canonical)
    mapped['chat_operations'] = _chat_receipts(conn, issues, canonical=canonical)
    for table, rows in mapped.items():
        report['invariants'][table] = dict(count=len(rows), mapped_rows_hash=_hash(sorted(rows, key=_hash)))
    report['invariants']['sequences'] = {row['name']: row['seq'] for row in conn.execute(
        'SELECT name,seq FROM sqlite_sequence WHERE name IN (' + ','.join('?' for _ in TABLES) + ')', TABLES)}
    preserved = {}
    for item in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        table = item['name']
        if table not in (*TABLES, 'chat_operations'):
            rows = [dict(row) for row in conn.execute('SELECT * FROM ' + _identifier(table))]
            preserved[table] = dict(count=len(rows), rows_hash=_hash(sorted(rows, key=_hash)))
    report['invariants']['preserved'] = preserved
    if list(conn.execute('PRAGMA foreign_key_check')):
        _issue(issues, 'foreign_key_violation', 'schema', count=1)
    if [tuple(row) for row in conn.execute('PRAGMA integrity_check')] != [('ok',)]:
        _issue(issues, 'database_integrity', 'schema', count=1)
    report['ready'] = not issues
    return report


def collaboration_identity(conn, _):
    from .migrations import MigrationError
    report = collaboration_identity_preflight(conn)
    if not report['ready']:
        error = MigrationError('Collaboration identity migration blocked (' + ', '.join(sorted({i['code'] for i in report['blockers']})) +
                               '). Preserve the backup and reconcile the opaque preflight report before retrying.')
        error.report = report
        raise error
    if conn.execute('PRAGMA foreign_keys').fetchone()[0] != 0:
        raise MigrationError('Collaboration identity requires the isolated FK-safe runner')
    mapped = _prepare(conn, [], [], canonical=False)
    receipts = _chat_receipts(conn, [], canonical=False)
    # Freeze known dependent triggers before replacing their parent tables.
    for row in list(conn.execute("SELECT name,tbl_name FROM sqlite_master WHERE type='trigger'")):
        if row['tbl_name'] in TABLES:
            conn.execute('DROP TRIGGER ' + _identifier(row['name']))
    for table in TABLES:
        conn.execute(TABLE_SQL[table].replace('CREATE TABLE ' + table, 'CREATE TABLE ' + table + '_v29', 1))
        rows = mapped[table]
        if rows:
            fields = list(rows[0])
            conn.executemany('INSERT INTO ' + table + '_v29(' + ','.join(fields) + ') VALUES (' + ','.join('?' for _ in fields) + ')',
                             [tuple(row[field] for field in fields) for row in rows])
        copied = [dict(row) for row in conn.execute('SELECT * FROM ' + table + '_v29')]
        if _hash(sorted(copied, key=_hash)) != report['invariants'][table]['mapped_rows_hash']:
            raise MigrationError('Collaboration row preservation invariant failed')
        conn.execute('DROP TABLE ' + table)
        conn.execute('ALTER TABLE ' + table + '_v29 RENAME TO ' + table)
    for row in receipts:
        conn.execute('UPDATE chat_operations SET result=? WHERE actor_key=? AND operation_id=?', (row['result'], row['actor_key'], row['operation_id']))
    if _hash(sorted([dict(row) for row in conn.execute('SELECT * FROM chat_operations')], key=_hash)) != report['invariants']['chat_operations']['mapped_rows_hash']:
        raise MigrationError('Historical chat receipt preservation invariant failed')
    for table, high_water in report['invariants']['sequences'].items():
        conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?', (high_water, table))
        if conn.execute('SELECT 1 FROM sqlite_sequence WHERE name=?', (table,)).fetchone() is None:
            conn.execute('INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)', (table, high_water))
    for statement in (*INDEX_SQL.values(), *TRIGGER_SQL.values()):
        conn.execute(statement)
    for table, expected in report['invariants']['preserved'].items():
        rows = [dict(row) for row in conn.execute('SELECT * FROM ' + _identifier(table))]
        if dict(count=len(rows), rows_hash=_hash(sorted(rows, key=_hash))) != expected:
            raise MigrationError('Collaboration historical evidence preservation invariant failed')
