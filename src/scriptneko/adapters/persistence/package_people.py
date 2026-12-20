"""Portable participant provenance, separate from login accounts and access.

Account mappings are explicit import choices. Historical people never appear in
account or membership queries; nullable author references keep their real FK.
All target SQL identifiers come from this module's frozen allowlist.
"""
from uuid import uuid4


V42_ATTRIBUTABLE_FIELDS = {
    'translator_editor_entries': ('last_edited_by',),
    'translator_editor_history': ('user_id',),
    'translator_edit_history': ('user_id',),
    'translator_comments': ('user_id',),
    'translator_tasks': ('assigned_to', 'created_by'),
    'translator_task_comments': ('user_id',),
    'task_activity': ('user_id',),
    'task_attachments': ('user_id',),
    'translator_editor_attachments': ('user_id',),
    'translator_chat_groups': ('created_by',),
    'translator_chat_group_messages': ('from_user_id',),
    'translator_translation_memory': ('created_by',),
    'translator_glossary': ('created_by',),
    'translator_editor_file_status': ('updated_by',),
    'translator_file_assignments': ('user_id', 'assigned_by'),
    'translator_dialogues': ('last_edited_by',),
    'translator_dialogue_history': ('user_id',),
}
ATTRIBUTABLE_FIELDS = V42_ATTRIBUTABLE_FIELDS | {
    'task_post_reactions': ('user_id',), 'ai_team_runs': ('actor_id',),
    'ai_team_proposals': ('accepted_by',),
    'ai_team_graphic_proposals': ('accepted_by',),
    'dialogue_tags': ('created_by', 'updated_by'),
    'dialogue_entry_tags': ('assigned_by',),
    'dialogue_tag_history': ('actor_id',),
    'project_graphics': ('created_by', 'assigned_to'),
    'project_graphic_versions': ('created_by', 'reviewed_by'),
    'project_graphic_localizations': ('updated_by',),
    'project_graphic_reviews': ('user_id',),
    'project_graphic_comments': ('user_id',),
    'project_graphic_tags': ('created_by',),
    'project_graphic_tag_assignments': ('assigned_by',),
    'task_graphic_links': ('created_by',),
    'project_graphic_activity': ('user_id',),
}
ROW_KEYS = {table: 'id' for table in ATTRIBUTABLE_FIELDS} | {
    'translator_editor_file_status': 'document_id',
    'translator_file_assignments': 'document_id',
}
_SCOPES = {
    'translator_editor_entries': 'SELECT d.project_id FROM translator_editor_entries r JOIN documents d ON d.id=r.document_id WHERE r.id=?',
    'translator_editor_history': 'SELECT d.project_id FROM translator_editor_history r JOIN translator_editor_entries e ON e.id=r.entry_id JOIN documents d ON d.id=e.document_id WHERE r.id=?',
    'translator_edit_history': 'SELECT d.project_id FROM translator_edit_history r JOIN documents d ON d.id=r.document_id WHERE r.id=?',
    'translator_comments': 'SELECT d.project_id FROM translator_comments r LEFT JOIN translator_editor_entries e ON e.id=r.entry_id JOIN documents d ON d.id=COALESCE(r.document_id,e.document_id) WHERE r.id=?',
    'translator_tasks': 'SELECT project_id FROM translator_tasks WHERE id=?',
    'translator_task_comments': 'SELECT t.project_id FROM translator_task_comments r JOIN translator_tasks t ON t.id=r.task_id WHERE r.id=?',
    'task_activity': 'SELECT t.project_id FROM task_activity r JOIN translator_tasks t ON t.id=r.task_id WHERE r.id=?',
    'task_attachments': 'SELECT t.project_id FROM task_attachments r JOIN translator_tasks t ON t.id=r.task_id WHERE r.id=?',
    'task_post_reactions': 'SELECT t.project_id FROM task_post_reactions r JOIN translator_tasks t ON t.id=r.task_id WHERE r.id=?',
    'translator_editor_attachments': 'SELECT d.project_id FROM translator_editor_attachments r JOIN documents d ON d.id=r.document_id WHERE r.id=?',
    'translator_chat_groups': 'SELECT project_id FROM translator_chat_groups WHERE id=?',
    'translator_chat_group_messages': 'SELECT g.project_id FROM translator_chat_group_messages r JOIN translator_chat_groups g ON g.id=r.group_id WHERE r.id=?',
    'translator_translation_memory': 'SELECT project_id FROM translator_translation_memory WHERE id=?',
    'translator_glossary': 'SELECT p.id FROM translator_glossary r JOIN projects p ON p.folder=r.project_folder WHERE r.id=?',
    'translator_editor_file_status': 'SELECT d.project_id FROM translator_editor_file_status r JOIN documents d ON d.id=r.document_id WHERE r.document_id=?',
    'translator_file_assignments': 'SELECT d.project_id FROM translator_file_assignments r JOIN documents d ON d.id=r.document_id WHERE r.document_id=?',
    'translator_dialogues': 'SELECT p.id FROM translator_dialogues r JOIN projects p ON p.folder=r.project_folder WHERE r.id=?',
    'translator_dialogue_history': 'SELECT p.id FROM translator_dialogue_history r JOIN translator_dialogues d ON d.id=r.dialogue_id JOIN projects p ON p.folder=d.project_folder WHERE r.id=?',
    'ai_team_runs': 'SELECT project_id FROM ai_team_runs WHERE id=?',
    'ai_team_proposals': 'SELECT project_id FROM ai_team_proposals WHERE id=?',
    'ai_team_graphic_proposals': 'SELECT project_id FROM ai_team_graphic_proposals WHERE id=?',
    'dialogue_tags': 'SELECT project_id FROM dialogue_tags WHERE id=?',
    'dialogue_entry_tags': 'SELECT d.project_id FROM dialogue_entry_tags r JOIN translator_editor_entries e ON e.id=r.entry_id JOIN documents d ON d.id=e.document_id WHERE r.id=?',
    'dialogue_tag_history': 'SELECT project_id FROM dialogue_tag_history WHERE id=?',
    **{name: f'SELECT project_id FROM {name} WHERE id=?' for name in (
        'project_graphics', 'project_graphic_versions', 'project_graphic_localizations',
        'project_graphic_reviews', 'project_graphic_comments', 'project_graphic_tags',
        'project_graphic_tag_assignments', 'task_graphic_links', 'project_graphic_activity')},
}


def package_people(conn, _):
    """V42: preserve missing historical authors without inventing accounts."""
    # The migration runner owns the isolated FK-safe transaction. These two
    # tables previously required accounts and discarded evidence on deletion.
    conn.execute('''CREATE TABLE translator_chat_group_messages_v42 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL REFERENCES translator_chat_groups(id) ON DELETE CASCADE,
        from_user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        body TEXT NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='translator_chat_group_messages'").fetchone()
    conn.execute('''INSERT INTO translator_chat_group_messages_v42
        SELECT id,group_id,from_user_id,body,created_at FROM translator_chat_group_messages''')
    conn.execute('DROP TABLE translator_chat_group_messages')
    conn.execute('ALTER TABLE translator_chat_group_messages_v42 RENAME TO translator_chat_group_messages')
    conn.execute('CREATE INDEX idx_chatgrp_msg_group ON translator_chat_group_messages(group_id,id)')
    if sequence:
        conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='translator_chat_group_messages'", (sequence[0],))
    conn.execute('''CREATE TABLE translator_file_assignments_v42 (
        document_id TEXT NOT NULL PRIMARY KEY REFERENCES documents(id) ON DELETE RESTRICT,
        user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        assigned_by INTEGER, assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''INSERT INTO translator_file_assignments_v42
        SELECT document_id,user_id,assigned_by,assigned_at FROM translator_file_assignments''')
    conn.execute('DROP TABLE translator_file_assignments')
    conn.execute('ALTER TABLE translator_file_assignments_v42 RENAME TO translator_file_assignments')
    conn.execute('''CREATE TABLE package_people (
        id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        label TEXT NOT NULL CHECK(length(label) BETWEEN 1 AND 1024),
        source_identity TEXT NOT NULL CHECK(length(source_identity) BETWEEN 1 AND 1024),
        mapped_user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL)''')
    conn.execute('CREATE INDEX package_people_project ON package_people(project_id,id)')
    conn.execute('CREATE INDEX package_people_account ON package_people(mapped_user_id,id)')
    conn.execute('''CREATE TABLE package_attributions (
        table_name TEXT NOT NULL, row_id TEXT NOT NULL, field_name TEXT NOT NULL,
        person_id TEXT NOT NULL REFERENCES package_people(id) ON DELETE CASCADE,
        PRIMARY KEY(table_name,row_id,field_name))''')
    conn.execute('CREATE INDEX package_attributions_person ON package_attributions(person_id)')
    conn.execute('''CREATE TABLE package_poll_votes (
        task_id INTEGER NOT NULL,
        person_id TEXT NOT NULL REFERENCES package_people(id) ON DELETE CASCADE,
        option_id INTEGER NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(task_id,person_id),
        FOREIGN KEY(task_id,option_id) REFERENCES task_poll_options(task_id,id) ON DELETE CASCADE)''')
    conn.execute('CREATE INDEX package_poll_results ON package_poll_votes(task_id,option_id)')
    # Historical migration inputs stay fixed when newer attributable tables arrive.
    for table in V42_ATTRIBUTABLE_FIELDS:
        key = ROW_KEYS[table]
        conn.execute(f'''CREATE TRIGGER package_attribution_delete_{table} AFTER DELETE ON {table}
            BEGIN DELETE FROM package_attributions WHERE table_name='{table}' AND row_id=CAST(OLD.{key} AS TEXT); END''')


def _target(table, row_id, field):
    if table not in ATTRIBUTABLE_FIELDS or field not in ATTRIBUTABLE_FIELDS[table]:
        raise ValueError('Unsupported portable attribution target')
    if table in {'ai_team_runs', 'ai_team_proposals','ai_team_graphic_proposals', 'dialogue_tags', 'dialogue_entry_tags', 'dialogue_tag_history',
                 'project_graphics', 'project_graphic_versions', 'project_graphic_localizations',
                 'project_graphic_reviews', 'project_graphic_comments', 'project_graphic_tags',
                 'project_graphic_tag_assignments', 'task_graphic_links', 'project_graphic_activity'}:
        if (not isinstance(row_id, str) or len(row_id) != 32
                or any(character not in '0123456789abcdef' for character in row_id)):
            raise ValueError('Portable attribution requires a hexadecimal row identity')
    elif ROW_KEYS[table] == 'id':
        if type(row_id) is not int or row_id <= 0:
            raise ValueError('Attribution row ID must be a positive integer')
    elif not isinstance(row_id, str) or not row_id or len(row_id) > 1024:
        raise ValueError('Attribution document ID must be a nonempty string')
    return str(row_id)


def create_person(conn, project_id, label, source_identity, mapped_user_id=None):
    for value in (label, source_identity):
        if not isinstance(value, str) or not value or len(value) > 1024:
            raise ValueError('Portable participant label and source identity must be nonempty strings')
    if mapped_user_id is not None and (type(mapped_user_id) is not int or mapped_user_id <= 0 or
            conn.execute('SELECT 1 FROM translator_users WHERE id=?', (mapped_user_id,)).fetchone() is None):
        raise ValueError('Explicit participant mapping must identify a local account')
    identity = uuid4().hex
    conn.execute('INSERT INTO package_people(id,project_id,label,source_identity,mapped_user_id) VALUES (?,?,?,?,?)',
                 (identity, project_id, label, source_identity, mapped_user_id))
    return identity


def attribute(conn, table, row_id, field, person_id):
    key = _target(table, row_id, field)
    scope = conn.execute(_SCOPES[table], (row_id,)).fetchone()
    person = conn.execute('SELECT project_id FROM package_people WHERE id=?', (person_id,)).fetchone()
    if scope is None or person is None or scope[0] != person[0]:
        raise ValueError('Attribution target and participant must belong to the same project')
    conn.execute('''INSERT INTO package_attributions(table_name,row_id,field_name,person_id) VALUES (?,?,?,?)
        ON CONFLICT(table_name,row_id,field_name) DO UPDATE SET person_id=excluded.person_id''',
                 (table, key, field, person_id))


def clear_attribution(conn, table, row_id, field):
    conn.execute('DELETE FROM package_attributions WHERE table_name=? AND row_id=? AND field_name=?',
                 (table, _target(table, row_id, field), field))


def export_person(conn, table, row_id, field):
    row = conn.execute('''SELECT p.id,p.label,p.source_identity,p.mapped_user_id
        FROM package_attributions a JOIN package_people p ON p.id=a.person_id
        WHERE a.table_name=? AND a.row_id=? AND a.field_name=?''',
                       (table, _target(table, row_id, field), field)).fetchone()
    return dict(row) if row else None


def _projection(table, alias, field, column):
    if table not in ATTRIBUTABLE_FIELDS or field not in ATTRIBUTABLE_FIELDS[table]:
        raise ValueError('Unsupported portable attribution projection')
    if not isinstance(alias, str) or not alias.isidentifier() or not alias.isascii():
        raise ValueError('Projection alias must be a trusted SQL identifier')
    return f'''(SELECT p.{column} FROM package_attributions a JOIN package_people p ON p.id=a.person_id
        WHERE a.table_name='{table}' AND a.row_id=CAST({alias}.{ROW_KEYS[table]} AS TEXT) AND a.field_name='{field}')'''


def label_sql(table, alias, field, account_label):
    """SQL fragment for code-owned expressions, retaining the original label."""
    return f'COALESCE({_projection(table, alias, field, "label")},{account_label})'


def identity_sql(table, alias, field, account_id):
    """Distinct contributor key: portable participants are never NULL guests."""
    return f"COALESCE('person:'||{_projection(table, alias, field, 'id')},'user:'||{account_id})"


def record_poll_vote(conn, task_id, person_id, option_id, updated_at=None):
    if any(type(value) is not int or value <= 0 for value in (task_id, option_id)):
        raise ValueError('Poll and option IDs must be positive integers')
    scope = conn.execute('SELECT project_id FROM translator_tasks WHERE id=?', (task_id,)).fetchone()
    person = conn.execute('SELECT project_id FROM package_people WHERE id=?', (person_id,)).fetchone()
    if scope is None or person is None or scope[0] != person[0]:
        raise ValueError('Poll and participant must belong to the same project')
    if updated_at is not None and (not isinstance(updated_at, str) or len(updated_at) > 1024):
        raise ValueError('Poll timestamp must be text')
    conn.execute('''INSERT INTO package_poll_votes(task_id,person_id,option_id,updated_at)
        VALUES (?,?,?,COALESCE(?,CURRENT_TIMESTAMP))
        ON CONFLICT(task_id,person_id) DO UPDATE SET option_id=excluded.option_id,updated_at=excluded.updated_at''',
                 (task_id, person_id, option_id, updated_at))


EFFECTIVE_HISTORICAL_VOTES = '''SELECT v.task_id,v.person_id,v.option_id,v.updated_at,p.mapped_user_id
    FROM package_poll_votes v JOIN package_people p ON p.id=v.person_id
    WHERE p.mapped_user_id IS NULL OR (
        NOT EXISTS(SELECT 1 FROM task_poll_votes live WHERE live.task_id=v.task_id AND live.user_id=p.mapped_user_id)
        AND NOT EXISTS(SELECT 1 FROM package_poll_votes newer JOIN package_people other ON other.id=newer.person_id
            WHERE newer.task_id=v.task_id AND other.mapped_user_id=p.mapped_user_id
              AND (newer.updated_at,newer.person_id)>(v.updated_at,v.person_id)))'''


def portable_poll_votes(conn, task_ids):
    """Effective historical votes for export; ordinary account votes stay separate."""
    identities = list(task_ids)
    if not identities:
        return []
    if any(type(value) is not int or value <= 0 for value in identities):
        raise ValueError('Poll IDs must be positive integers')
    result = []
    # Bound parameter groups avoid SQLite's variable limit for large projects.
    for start in range(0, len(identities), 500):
        chunk = identities[start:start + 500]
        rows = conn.execute('''SELECT v.*,p.label,p.source_identity FROM (''' + EFFECTIVE_HISTORICAL_VOTES +
            ''') v JOIN package_people p ON p.id=v.person_id WHERE v.task_id IN (''' + ','.join('?' for _ in chunk) +
            ') ORDER BY v.task_id,v.person_id', chunk)
        for row in rows:
            result.append(dict(task_id=row['task_id'], option_id=row['option_id'], updated_at=row['updated_at'],
                               participant=dict(id=row['person_id'], label=row['label'], source_identity=row['source_identity'],
                                                mapped_user_id=row['mapped_user_id'])))
    return result
