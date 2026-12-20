"""Typed checkpoints attached to the existing AI-team run and image-edit queue."""


def graphic_ai_workflow(conn, _):
    conn.execute('''CREATE TABLE ai_team_graphic_workflow_items (
        run_id TEXT NOT NULL REFERENCES ai_team_runs(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id),
        graphic_id TEXT NOT NULL REFERENCES project_graphics(id),
        position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 99),
        source_version_id TEXT NOT NULL REFERENCES project_graphic_versions(id),
        source_sha256 TEXT NOT NULL CHECK(length(source_sha256)=64),
        graphic_revision INTEGER NOT NULL CHECK(graphic_revision>=0),
        tag_revision INTEGER NOT NULL CHECK(tag_revision>=0),
        localization_revision INTEGER NOT NULL CHECK(localization_revision>=0),
        stage TEXT NOT NULL CHECK(stage IN ('detect','edit','quality','publish','done')),
        state TEXT NOT NULL CHECK(state IN ('pending','running','waiting','completed','skipped','failed')),
        attempt_id TEXT REFERENCES ai_team_attempts(id),
        analysis_cache_key TEXT, quality_cache_key TEXT,
        image_job_id TEXT REFERENCES graphic_image_edits(id),
        result TEXT NOT NULL CHECK(json_valid(result)), error_code TEXT,
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        created_at REAL NOT NULL, updated_at REAL NOT NULL,
        PRIMARY KEY(run_id,graphic_id), UNIQUE(run_id,position),
        FOREIGN KEY(run_id,project_id) REFERENCES ai_team_runs(id,project_id) ON DELETE CASCADE,
        FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
        FOREIGN KEY(project_id,graphic_id,source_version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id))''')
    conn.execute('CREATE INDEX ai_team_graphic_workflow_stage ON ai_team_graphic_workflow_items(run_id,state,stage,position)')
    conn.execute('CREATE UNIQUE INDEX ai_team_graphic_workflow_job ON ai_team_graphic_workflow_items(image_job_id) WHERE image_job_id IS NOT NULL')
    conn.execute('CREATE UNIQUE INDEX ai_team_graphic_workflow_attempt ON ai_team_graphic_workflow_items(attempt_id) WHERE attempt_id IS NOT NULL')
