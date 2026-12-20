"""V31: restore attachment query clocks lost when the table was rebuilt.

The existing clock is advanced once so pre-upgrade pages cannot remain valid
after attachment changes that V29/V30 did not record. Rows and other triggers
are preserved; an unknown trigger with a host-owned name fails closed.
"""

import re

from .project_identity_migration import _sql_signature

TABLE = 'translator_editor_attachments'


def attachment_clocks():
    return {
        f'query_clock_{TABLE}_{action.lower()}': f'''CREATE TRIGGER query_clock_{TABLE}_{action.lower()}
            AFTER {action} ON {TABLE} BEGIN
            UPDATE dialogue_query_clock SET revision=revision+1 WHERE id=1;
            END'''
        for action in ('INSERT', 'UPDATE', 'DELETE')
    }


def attachment_clock_issues(conn):
    existing = {row['name']: row['sql'] for row in conn.execute(
        "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (TABLE,))}
    return [name for name, sql in attachment_clocks().items()
            if name not in existing or _sql_signature(existing[name]) != _sql_signature(sql)]


def restore_attachment_query_clocks(conn, _):
    from .migrations import MigrationError

    clocks = [dict(row) for row in conn.execute('SELECT id,epoch,revision FROM dialogue_query_clock')]
    if (len(clocks) != 1 or clocks[0]['id'] != 1 or
            not isinstance(clocks[0]['epoch'], str) or not re.fullmatch('[0-9a-f]{32}', clocks[0]['epoch']) or
            type(clocks[0]['revision']) is not int or not 0 <= clocks[0]['revision'] < (1 << 63) - 1):
        raise MigrationError('Invalid dialogue query clock; preserve the backup and reconcile before retrying')
    for name, sql in attachment_clocks().items():
        found = conn.execute('SELECT type,sql FROM sqlite_master WHERE name=?', (name,)).fetchone()
        if found is None:
            conn.execute(sql)
        elif found['type'] != 'trigger' or _sql_signature(found['sql'] or '') != _sql_signature(sql):
            raise MigrationError('Unknown attachment query trigger; preserve the backup and reconcile before retrying')
    conn.execute('UPDATE dialogue_query_clock SET revision=revision+1 WHERE id=1')
