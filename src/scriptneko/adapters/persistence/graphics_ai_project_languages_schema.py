"""V60: project-owned language settings and inert historical graphics runs.

The old graphics settings allowed a separate source language. A historical
snapshot must record that actual selection before the redundant option is
removed. Provider exchanges, image bytes and paid usage remain evidence; no
upgrade can submit a provider request or publish a historical output.
"""
import json

from scriptneko.domain.ai_team import digest
from scriptneko.languages import locale


ACTIVE = {'queued', 'running', 'paused', 'uncertain'}


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _settings(value):
    if type(value) is not dict or 'source_locale' not in value:
        raise ValueError('Historical graphics settings require their source language')
    selected = locale(value.pop('source_locale'))
    return selected


def _retire_job(conn, job_id):
    row = conn.execute('SELECT * FROM graphic_image_edits WHERE id=?', (job_id,)).fetchone()
    if row is None or row['state'] in {'applied', 'failed', 'cancelled'}:
        return
    if not row['dispatch_started']:
        state = 'cancelled'
        # Only proof of no transport dispatch allows refunding unused budget.
        conn.execute("""UPDATE ai_assistant_token_reservations
            SET state='settled',reported_tokens=0,charged_tokens=0
            WHERE exchange_id=? AND state='reserved'""", (job_id,))
    elif row['state'] in {'received', 'ready'}:
        state = 'cancelled'
    else:
        state = 'uncertain'
        conn.execute("UPDATE ai_assistant_token_reservations SET state='unknown' WHERE exchange_id=? AND state='reserved'", (job_id,))
    conn.execute("""UPDATE graphic_image_edits SET state=?,cancel_requested=1,
        error_code='imported',lease_owner=NULL,lease_until=NULL,revision=revision+1
        WHERE id=?""", (state, job_id))


def graphics_ai_project_languages(conn, _):
    for row in conn.execute('SELECT id,metadata FROM projects WHERE metadata IS NOT NULL').fetchall():
        metadata = json.loads(row['metadata'])
        if '_graphics_ai' in metadata:
            _settings(metadata['_graphics_ai'])
            conn.execute('UPDATE projects SET metadata=? WHERE id=?', (_json(metadata), row['id']))

    for row in conn.execute('SELECT id,state,settings,snapshot,source FROM ai_team_runs').fetchall():
        source = json.loads(row['source'])
        if type(source) is not dict or source.get('workflow') != 'graphics_localization':
            continue
        saved, snapshot = json.loads(row['settings']), json.loads(row['snapshot'])
        selected = _settings(saved)
        snapshot['context']['source_locale'] = selected
        snapshot['settings_revision'] = digest(saved)
        active = row['state'] in ACTIVE
        conn.execute('UPDATE ai_team_runs SET settings=?,snapshot=? WHERE id=?',
                     (_json(saved), _json(snapshot), row['id']))
        if not active:
            continue
        for job in conn.execute('SELECT image_job_id FROM ai_team_graphic_workflow_items WHERE run_id=? AND image_job_id IS NOT NULL', (row['id'],)).fetchall():
            _retire_job(conn, job['image_job_id'])
        # Analysis dispatch requires its request journal. A reserved attempt
        # without that journal never reached the irreversible provider boundary.
        conn.execute("""UPDATE ai_assistant_token_reservations
            SET state='settled',reported_tokens=0,charged_tokens=0
            WHERE state='reserved' AND exchange_id IN
            (SELECT id FROM ai_team_attempts WHERE run_id=? AND state='dispatching' AND request IS NULL)""", (row['id'],))
        conn.execute("""UPDATE ai_team_attempts SET state='failed',error_code='imported',usage_tokens=0
            WHERE run_id=? AND state='dispatching' AND request IS NULL""", (row['id'],))
        conn.execute("""UPDATE ai_team_attempts SET state='uncertain',error_code='imported'
            WHERE run_id=? AND state='dispatching' AND request IS NOT NULL""", (row['id'],))
        conn.execute("""UPDATE ai_assistant_token_reservations SET state='unknown'
            WHERE state='reserved' AND exchange_id IN
            (SELECT id FROM ai_team_attempts WHERE run_id=? AND state='uncertain')""", (row['id'],))
        conn.execute("""UPDATE ai_team_graphic_workflow_items SET state='failed',
            error_code='imported',revision=revision+1
            WHERE run_id=? AND state IN ('pending','running','waiting')""", (row['id'],))
        conn.execute("""UPDATE ai_team_runs SET state='imported',revision=revision+1,
            error_code='imported',control_request=NULL,lease_owner=NULL,lease_until=NULL
            WHERE id=?""", (row['id'],))

    # Typed command receipts can contain the old configuration. Fingerprints,
    # raw exchanges and unrelated receipts are never rewritten.
    for row in conn.execute('SELECT actor_key,operation_id,result FROM ai_team_operations').fetchall():
        value = json.loads(row['result'])
        if type(value) is not dict:
            continue
        changed = False
        run = value.get('run')
        for saved in (value.get('settings'), run.get('settings') if type(run) is dict else None):
            if type(saved) is dict and {'source_locale', 'detector', 'editor', 'quality'} <= set(saved):
                _settings(saved)
                changed = True
        if type(run) is dict:
            current = conn.execute("SELECT state,revision FROM ai_team_runs WHERE id=? AND json_extract(source,'$.workflow')='graphics_localization'", (run.get('id'),)).fetchone()
            if current and current['state'] == 'imported':
                run.update(state='imported', revision=current['revision'])
                changed = True
        if changed:
            conn.execute('UPDATE ai_team_operations SET result=? WHERE actor_key=? AND operation_id=?',
                         (_json(value), row['actor_key'], row['operation_id']))
