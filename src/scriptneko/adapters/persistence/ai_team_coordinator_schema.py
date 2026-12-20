"""V57: optional model coordinator, without changing any admitted paid stage.

Existing execution plans remain immutable. Only configuration envelopes gain a
disabled role; requests, responses, counters, identities and receipts' command
fingerprints retain their exact historical values.
"""
from copy import deepcopy
import json
import re

from scriptneko.domain.ai_team import ROLE_PROMPTS, defaults, digest, settings


ROLE_TABLES = (
    'ai_team_proposals', 'ai_team_attempts', 'ai_team_task_origins',
    'ai_team_graphic_proposals', 'ai_team_graphic_task_origins',
)
OLD_ROLES = {'translator', 'proofreader', 'lore'}


def upgraded_settings(value):
    value = deepcopy(value)
    if type(value) is not dict or type(value.get('roles')) is not dict:
        raise ValueError('Invalid historical AI-team settings')
    if set(value['roles']) == OLD_ROLES:
        value['roles']['coordinator'] = defaults()['roles']['coordinator']
    # V56 already upgraded projects/runs, but older durable operation responses
    # may still carry their pre-V56 configuration envelopes.
    for role, row in value['roles'].items():
        if role in OLD_ROLES and type(row) is dict and 'prompts' not in row:
            row['prompts'] = deepcopy(ROLE_PROMPTS[role])
    return settings(value)


def _expand_role_constraint(conn, table):
    original = conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?', ('table', table)).fetchone()[0]
    clause = "CHECK(role IN ('translator','proofreader','lore'))"
    if original.count(clause) != 1:
        raise ValueError('Unexpected historical AI-team role constraint')
    objects = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL ORDER BY type,name", (table,)).fetchall()
    temporary = table + '_v57'
    replacement, count = re.subn(r'^CREATE TABLE\s+(?:"' + table + r'"|' + table + r')(?=\s|\()', 'CREATE TABLE ' + temporary, original, count=1, flags=re.I)
    if count != 1:
        raise ValueError('Unexpected historical AI-team table definition')
    conn.execute(replacement.replace(clause, "CHECK(role IN ('translator','proofreader','lore','coordinator'))"))
    columns = ','.join('"' + row['name'] + '"' for row in conn.execute('PRAGMA table_info(' + table + ')'))
    conn.execute('INSERT INTO ' + temporary + '(' + columns + ') SELECT ' + columns + ' FROM ' + table)
    conn.execute('DROP TABLE ' + table)
    conn.execute('ALTER TABLE ' + temporary + ' RENAME TO ' + table)
    for row in objects:
        conn.execute(row['sql'])


def _receipt(value):
    """Upgrade public response envelopes only, never original command identity."""
    if type(value) is not dict:
        return value
    value = deepcopy(value)
    if 'settings' in value:
        value['settings'] = upgraded_settings(value['settings'])
        if 'revision' in value and 'presets' in value:
            value['revision'] = digest(value['settings'])
            # This field did not exist before the optional graphics module.
            value.setdefault('graphics_available', False)
    if 'entry_count' in value:
        # Pre-V56 responses described dialogue-only runs. Preserve their
        # historical count/state, rather than rereading today's execution row.
        value['item_count'] = value.pop('entry_count')
        value['kind'] = 'dialogues'
        value['graphic_ids'] = []
        value['tokens_reserved'] = 0
    if 'run' in value:
        value['run'] = _receipt(value['run'])
    if type(value.get('proposal')) is dict:
        value['proposal'].setdefault('kind', 'dialogues')
    if 'presets' in value:
        value['presets'] = [_receipt(row) for row in value['presets']]
    return value


def ai_team_coordinator(conn, _):
    for table in ROLE_TABLES:
        _expand_role_constraint(conn, table)
    for row in conn.execute('SELECT id,metadata FROM projects WHERE metadata IS NOT NULL').fetchall():
        metadata = json.loads(row['metadata'])
        if '_ai_team' in metadata:
            metadata['_ai_team'] = upgraded_settings(metadata['_ai_team'])
            conn.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(metadata, ensure_ascii=False), row['id']))
    for row in conn.execute('SELECT id,settings,snapshot FROM ai_team_runs').fetchall():
        saved = upgraded_settings(json.loads(row['settings']))
        snapshot = json.loads(row['snapshot'])
        snapshot['settings_revision'] = digest(saved)
        conn.execute('UPDATE ai_team_runs SET settings=?,snapshot=? WHERE id=?',
            (json.dumps(saved, ensure_ascii=False), json.dumps(snapshot, ensure_ascii=False), row['id']))
    for row in conn.execute('SELECT actor_key,operation_id,result FROM ai_team_operations').fetchall():
        result = json.loads(row['result'])
        updated = _receipt(result)
        if updated != result:
            conn.execute('UPDATE ai_team_operations SET result=? WHERE actor_key=? AND operation_id=?',
                (json.dumps(updated, ensure_ascii=False, separators=(',', ':')), row['actor_key'], row['operation_id']))
