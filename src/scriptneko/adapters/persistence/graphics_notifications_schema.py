"""V55 adds one closed graphics target while retaining existing feed rows."""
from .collaboration_identity_schema import _snapshot_invalid, _target_invalid
import re


def graphics_notifications(conn):
    table = 'translator_editor_notifications'
    sql = conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?', ('table',table)).fetchone()[0]
    before = "target_kind IN ('task','entry','none','chat')"
    if before not in sql:
        raise ValueError('Unexpected notification target contract')
    indexes = [row[0] for row in conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (table,))]
    triggers = [tuple(row) for row in conn.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND sql LIKE ?", ('%'+table+'%',))]
    for name,_ in triggers:
        if not name.replace('_','').isalnum():
            raise ValueError('Invalid trigger identifier')
        conn.execute('DROP TRIGGER '+name)
    renamed, count = re.subn(r'^CREATE TABLE "?'+table+r'"?', 'CREATE TABLE '+table+'_v55', sql, count=1)
    if count != 1:
        raise ValueError('Unexpected notification table definition')
    conn.execute(renamed.replace(before,"target_kind IN ('task','entry','none','chat','graphic')"))
    fields = ','.join(row[1] for row in conn.execute('PRAGMA table_info('+table+')'))
    maximum = conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?',(table,)).fetchone()
    conn.execute(f'INSERT INTO {table}_v55({fields}) SELECT {fields} FROM {table}')
    conn.execute('DROP TABLE '+table)
    conn.execute('ALTER TABLE '+table+'_v55 RENAME TO '+table)
    if maximum:
        conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?',(maximum[0],table))
    for statement in indexes:
        conn.execute(statement)
    for name,statement in triggers:
        if name not in {'collaboration_notification_insert','collaboration_notification_update'}:
            conn.execute(statement)
    keys = "'version','project_id','project_folder','graphic_id','version_id','comment_id'"
    graphics_invalid = f'''json_type(NEW.context_snapshot) IS NOT 'object'
        OR (SELECT COUNT(*) FROM json_each(NEW.context_snapshot)) != 6
        OR (SELECT COUNT(DISTINCT key) FROM json_each(NEW.context_snapshot)) != 6
        OR EXISTS(SELECT 1 FROM json_each(NEW.context_snapshot) WHERE key NOT IN ({keys}))
        OR json_type(NEW.context_snapshot,'$.version') IS NOT 'integer'
        OR json_extract(NEW.context_snapshot,'$.version') IS NOT 1
        OR json_extract(NEW.context_snapshot,'$.project_id') IS NOT NEW.project_id
        OR json_type(NEW.context_snapshot,'$.project_folder') IS NOT 'text'
        OR json_type(NEW.context_snapshot,'$.graphic_id') IS NOT 'text'
        OR json_type(NEW.context_snapshot,'$.version_id') NOT IN ('text','null')
        OR json_type(NEW.context_snapshot,'$.comment_id') NOT IN ('text','null')
        OR NEW.document_id IS NOT NULL OR NEW.entry_id IS NOT NULL OR NEW.task_id IS NOT NULL
        OR NOT EXISTS(SELECT 1 FROM project_graphics g WHERE g.project_id=NEW.project_id AND g.id=json_extract(NEW.context_snapshot,'$.graphic_id'))
        OR (json_type(NEW.context_snapshot,'$.version_id')='text' AND NOT EXISTS(
            SELECT 1 FROM project_graphic_versions v WHERE v.project_id=NEW.project_id
                AND v.graphic_id=json_extract(NEW.context_snapshot,'$.graphic_id') AND v.id=json_extract(NEW.context_snapshot,'$.version_id')))
        OR (json_type(NEW.context_snapshot,'$.comment_id')='text' AND NOT EXISTS(
            SELECT 1 FROM project_graphic_comments c WHERE c.project_id=NEW.project_id
                AND c.graphic_id=json_extract(NEW.context_snapshot,'$.graphic_id') AND c.id=json_extract(NEW.context_snapshot,'$.comment_id')))'''
    for action in ('INSERT','UPDATE'):
        immutable = '' if action == 'INSERT' else ''' OR NEW.project_id IS NOT OLD.project_id
            OR NEW.context_snapshot IS NOT OLD.context_snapshot OR NEW.target_kind IS NOT OLD.target_kind
            OR (NEW.document_id IS NOT NULL AND NEW.document_id IS NOT OLD.document_id)
            OR (NEW.entry_id IS NOT NULL AND NEW.entry_id IS NOT OLD.entry_id)
            OR (NEW.task_id IS NOT NULL AND NEW.task_id IS NOT OLD.task_id)'''
        conn.execute(f'''CREATE TRIGGER collaboration_notification_{action.lower()} BEFORE {action} ON {table}
            WHEN (NEW.target_kind='graphic' AND ({graphics_invalid}))
                OR (NEW.target_kind!='graphic' AND (({_snapshot_invalid(notification=True)}) OR ({_target_invalid(notification=True)})))
                {immutable}
            BEGIN SELECT RAISE(ABORT,'Collaboration target identity mismatch'); END''')
