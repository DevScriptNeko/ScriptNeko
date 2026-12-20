"""V56 typed graphics runs; leases and technical exchanges retain one pipeline."""
from copy import deepcopy
import json

from scriptneko.domain.ai_team import ROLE_PROMPTS, digest


def _settings(value):
    value = deepcopy(value)
    for role, row in value['roles'].items():
        row['prompts'] = deepcopy(ROLE_PROMPTS[role])
    return value


def ai_team_graphics(conn, _):
    # The migration runner disables foreign keys for this isolated rebuild and
    # checks every relationship before commit. Dependent tables keep their IDs.
    conn.execute('''CREATE TABLE ai_team_runs_v56 (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        kind TEXT NOT NULL CHECK(kind IN ('dialogues','graphics')),
        document_id TEXT REFERENCES documents(id),
        actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        state TEXT NOT NULL CHECK(state IN ('queued','running','paused','uncertain','failed','awaiting_review','completed','cancelled','imported')),
        revision INTEGER NOT NULL DEFAULT 0, snapshot TEXT NOT NULL, settings TEXT NOT NULL,
        source TEXT NOT NULL, next_role INTEGER NOT NULL DEFAULT 0,
        calls_used INTEGER NOT NULL DEFAULT 0, tokens_used INTEGER NOT NULL DEFAULT 0,
        tokens_reserved INTEGER NOT NULL DEFAULT 0,
        usage_known INTEGER NOT NULL DEFAULT 1 CHECK(usage_known IN (0,1)),
        error_code TEXT, control_request TEXT, lease_owner TEXT, lease_until REAL,
        created_at REAL NOT NULL, updated_at REAL NOT NULL,
        CHECK((kind='dialogues' AND document_id IS NOT NULL) OR (kind='graphics' AND document_id IS NULL)))''')
    conn.execute("INSERT INTO ai_team_runs_v56 SELECT id,project_id,'dialogues',document_id,actor_id,state,revision,snapshot,settings,source,next_role,calls_used,tokens_used,0,usage_known,error_code,control_request,lease_owner,lease_until,created_at,updated_at FROM ai_team_runs")
    conn.execute('DROP TABLE ai_team_runs')
    conn.execute('ALTER TABLE ai_team_runs_v56 RENAME TO ai_team_runs')
    conn.execute('CREATE INDEX ai_team_queue ON ai_team_runs(state,created_at,id)')
    conn.execute('CREATE INDEX ai_team_project_runs ON ai_team_runs(project_id,created_at,id)')
    conn.execute('ALTER TABLE ai_team_attempts ADD COLUMN token_reservation INTEGER NOT NULL DEFAULT 0')
    conn.execute("CREATE UNIQUE INDEX ai_team_active_document ON ai_team_runs(document_id) WHERE kind='dialogues' AND state IN ('queued','running','paused','uncertain','awaiting_review') AND json_extract(source,'$.channel')='internal'")
    conn.execute('''CREATE TABLE ai_team_run_graphics (
        run_id TEXT NOT NULL REFERENCES ai_team_runs(id) ON DELETE CASCADE,
        graphic_id TEXT NOT NULL REFERENCES project_graphics(id),
        PRIMARY KEY(run_id,graphic_id))''')
    conn.execute('''CREATE TABLE ai_team_graphic_uploads (
        run_id TEXT NOT NULL REFERENCES ai_team_runs(id) ON DELETE CASCADE,
        graphic_id TEXT NOT NULL REFERENCES project_graphics(id),
        upload_id TEXT NOT NULL REFERENCES graphic_upload_sessions(id) ON DELETE CASCADE,
        PRIMARY KEY(run_id,graphic_id))''')
    conn.execute('CREATE INDEX ai_team_graphic_upload_pin ON ai_team_graphic_uploads(upload_id,run_id)')
    conn.execute('''CREATE TABLE ai_team_graphic_proposals (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES ai_team_runs(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL REFERENCES project_graphics(id),
        base_revision INTEGER NOT NULL, evidence TEXT NOT NULL, actions TEXT NOT NULL,
        rationale TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('translator','proofreader','lore')),
        diagnostics TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','accepted','rejected','superseded')),
        revision INTEGER NOT NULL DEFAULT 0, accepted_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        accepted_operation_id TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
        UNIQUE(run_id,graphic_id))''')
    conn.execute('CREATE INDEX ai_team_graphic_proposal_project ON ai_team_graphic_proposals(project_id,run_id,id)')
    conn.execute('''CREATE TABLE ai_team_graphic_task_origins (
        task_id INTEGER PRIMARY KEY REFERENCES translator_tasks(id) ON DELETE CASCADE,
        run_id TEXT NOT NULL REFERENCES ai_team_runs(id),
        proposal_id TEXT NOT NULL REFERENCES ai_team_graphic_proposals(id),
        role TEXT NOT NULL CHECK(role IN ('translator','proofreader','lore')),
        provider TEXT NOT NULL, model TEXT NOT NULL)''')
    for table in ('ai_team_runs','ai_team_graphic_proposals'):
        conn.execute(f'''CREATE TRIGGER package_attribution_delete_{table} AFTER DELETE ON {table}
            BEGIN DELETE FROM package_attributions WHERE table_name='{table}' AND row_id=OLD.id; END''')
    for row in conn.execute('SELECT id,metadata FROM projects WHERE metadata IS NOT NULL').fetchall():
        metadata = json.loads(row['metadata'])
        if '_ai_team' in metadata:
            metadata['_ai_team'] = _settings(metadata['_ai_team'])
            conn.execute('UPDATE projects SET metadata=? WHERE id=?',(json.dumps(metadata,ensure_ascii=False),row['id']))
    for row in conn.execute('SELECT id,settings,snapshot FROM ai_team_runs').fetchall():
        saved = _settings(json.loads(row['settings']))
        snapshot = json.loads(row['snapshot'])
        snapshot['settings_revision'] = digest(saved)
        snapshot['provider_plan']['role_prompts']={role:saved['roles'][role]['prompts']['dialogues'] for role in snapshot['provider_plan']['roles']}
        conn.execute('UPDATE ai_team_runs SET settings=?,snapshot=? WHERE id=?',
            (json.dumps(saved,ensure_ascii=False),json.dumps(snapshot,ensure_ascii=False),row['id']))
