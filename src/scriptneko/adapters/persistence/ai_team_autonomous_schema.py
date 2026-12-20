"""V58: autonomous outcomes without executing historical review proposals.

Existing paid exchanges and frozen plans remain byte-for-byte evidence. Manual
review runs are archived, never silently published during schema adoption.
"""
from copy import deepcopy
import json
import re


def _remove_review_state(conn):
    table = 'ai_team_runs'
    original = conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?', ('table', table)).fetchone()[0]
    if original.count(",'awaiting_review'") != 1:
        raise ValueError('Unexpected historical AI-team run states')
    objects = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL ORDER BY type,name", (table,)).fetchall()
    temporary = table + '_v58'
    replacement, count = re.subn(r'^CREATE TABLE\s+(?:"' + table + r'"|' + table + r')(?=\s|\()', 'CREATE TABLE ' + temporary, original, count=1, flags=re.I)
    if count != 1:
        raise ValueError('Unexpected historical AI-team run definition')
    conn.execute(replacement.replace(",'awaiting_review'", ''))
    columns = ','.join('"' + row['name'] + '"' for row in conn.execute('PRAGMA table_info(' + table + ')'))
    conn.execute('INSERT INTO ' + temporary + '(' + columns + ') SELECT ' + columns + ' FROM ' + table)
    conn.execute('DROP TABLE ' + table)
    conn.execute('ALTER TABLE ' + temporary + ' RENAME TO ' + table)
    for row in objects:
        conn.execute(row['sql'].replace(",'awaiting_review'", ''))


def _receipt(value, conn):
    if type(value) is not dict:
        return value
    value = deepcopy(value)
    run = value.get('run')
    if type(run) is dict:
        stored = conn.execute('SELECT state,revision,snapshot FROM ai_team_runs WHERE id=?', (run.get('id'),)).fetchone()
        if stored:
            snapshot = json.loads(stored['snapshot'])
            run['entry_keys'] = [entry['unit_id'] for entry in snapshot.get('entries', [])]
            if stored['state'] == 'imported':
                run.update(state='imported', revision=stored['revision'])
        else:
            run['entry_keys'] = []
    proposal = value.get('proposal')
    if type(proposal) is dict:
        proposal.pop('can_accept', None)
        proposal.pop('can_decide', None)
        proposal.pop('execution_results', None)
        proposal['execution'] = None
        if proposal.get('kind') == 'dialogues':
            stored = conn.execute('SELECT snapshot FROM ai_team_runs WHERE id=?', (proposal.get('run_id'),)).fetchone()
            entries = json.loads(stored['snapshot']).get('entries', []) if stored else []
            entry = next((entry for entry in entries if entry['id'] == proposal.get('entry_id')), None)
            proposal.update(unit_id=entry['unit_id'] if entry else '', speaker=entry['speaker'] if entry else None)
    return value


def ai_team_autonomous(conn, _):
    unfinished = "('queued','running','paused','uncertain','failed','awaiting_review')"
    for table in ('ai_team_proposals', 'ai_team_graphic_proposals'):
        conn.execute('ALTER TABLE ' + table + ' ADD COLUMN execution TEXT CHECK(execution IS NULL OR json_valid(execution))')
        conn.execute("UPDATE " + table + " SET state='superseded',revision=revision+1 WHERE state='pending' AND run_id IN (SELECT id FROM ai_team_runs WHERE state IN " + unfinished + ")")
    conn.execute("DELETE FROM ai_team_graphic_uploads WHERE run_id IN (SELECT id FROM ai_team_runs WHERE state IN " + unfinished + ")")
    conn.execute("UPDATE ai_team_runs SET state='imported',revision=revision+1,lease_owner=NULL,lease_until=NULL,control_request=NULL WHERE state IN " + unfinished)
    _remove_review_state(conn)
    for row in conn.execute('SELECT actor_key,operation_id,result FROM ai_team_operations').fetchall():
        original = json.loads(row['result'])
        updated = _receipt(original, conn)
        if updated != original:
            conn.execute('UPDATE ai_team_operations SET result=? WHERE actor_key=? AND operation_id=?',
                         (json.dumps(updated, ensure_ascii=False), row['actor_key'], row['operation_id']))
