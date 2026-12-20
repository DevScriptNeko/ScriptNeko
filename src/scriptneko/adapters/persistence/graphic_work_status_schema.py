"""V62: five persisted work statuses, independent of immutable review evidence."""
import re

from .graphic_status_receipts import migrate_graphic_status_receipts


def graphic_work_status(conn, _):
    table, temporary = 'project_graphic_localizations', 'project_graphic_localizations_v62'
    original = conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?', ('table', table)).fetchone()[0]
    clause = "CHECK(status IN ('not_started','in_progress','in_review','approved','changes_requested'))"
    if original.count(clause) != 1:
        raise ValueError('Unexpected historical graphic work status constraint')
    objects = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL ORDER BY type,name", (table,)).fetchall()
    replacement, count = re.subn(r'^CREATE TABLE\s+(?:"' + table + r'"|' + table + r')(?=\s|\()',
                                 'CREATE TABLE ' + temporary, original, count=1, flags=re.I)
    if count != 1:
        raise ValueError('Unexpected historical graphic localization table definition')
    conn.execute(replacement.replace(clause, "CHECK(status IN ('not_started','in_progress','todo','in_review','approved'))"))
    reset = """l.status='changes_requested' OR EXISTS(
        SELECT 1 FROM project_graphic_versions v JOIN project_graphics g ON g.id=l.graphic_id AND g.project_id=l.project_id
        WHERE v.id=l.current_version_id AND v.graphic_id=l.graphic_id AND v.project_id=l.project_id
        AND v.source_version_id IS NOT g.current_source_version_id)"""
    columns = [row['name'] for row in conn.execute('PRAGMA table_info(' + table + ')')]
    selected = ['CASE WHEN ' + reset + " THEN 'todo' ELSE l.status END" if name == 'status'
                else 'l.revision+CASE WHEN ' + reset + ' THEN 1 ELSE 0 END' if name == 'revision'
                else 'l."' + name + '"' for name in columns]
    conn.execute('INSERT INTO ' + temporary + '(' + ','.join('"' + name + '"' for name in columns)
                 + ') SELECT ' + ','.join(selected) + ' FROM ' + table + ' l')
    conn.execute('DROP TABLE ' + table)
    conn.execute('ALTER TABLE ' + temporary + ' RENAME TO ' + table)
    for row in objects:
        conn.execute(row['sql'])
    migrate_graphic_status_receipts(conn)
