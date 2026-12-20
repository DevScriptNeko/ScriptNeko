"""V59: typed graphics workflow checkpoints and scoped immutable analysis cache."""
import re

from .graphic_ai_workflow_schema import graphic_ai_workflow


def _expand_attempt_roles(conn):
    table = 'ai_team_attempts'
    original = conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?',
                            ('table', table)).fetchone()[0]
    clause = "CHECK(role IN ('translator','proofreader','lore','coordinator'))"
    if original.count(clause) != 1:
        raise ValueError('Unexpected AI-team attempt role constraint')
    objects = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') "
                           "AND sql IS NOT NULL ORDER BY type,name", (table,)).fetchall()
    replacement, count = re.subn(r'^CREATE TABLE\s+(?:"ai_team_attempts"|ai_team_attempts)(?=\s|\()',
                                'CREATE TABLE ai_team_attempts_v59', original, count=1, flags=re.I)
    if count != 1:
        raise ValueError('Unexpected AI-team attempt table definition')
    expanded = "CHECK(role IN ('translator','proofreader','lore','coordinator','graphic_detector','graphic_quality'))"
    conn.execute(replacement.replace(clause, expanded))
    columns = ','.join('"' + row['name'] + '"' for row in conn.execute('PRAGMA table_info(ai_team_attempts)'))
    conn.execute('INSERT INTO ai_team_attempts_v59(' + columns + ') SELECT ' + columns + ' FROM ai_team_attempts')
    conn.execute('DROP TABLE ai_team_attempts')
    conn.execute('ALTER TABLE ai_team_attempts_v59 RENAME TO ai_team_attempts')
    for row in objects:
        conn.execute(row['sql'])


def graphics_ai_automation(conn, projects_file):
    _expand_attempt_roles(conn)
    conn.execute('CREATE UNIQUE INDEX ai_team_run_project_identity ON ai_team_runs(id,project_id)')
    conn.execute('''CREATE TABLE graphic_analysis_cache (
        project_id TEXT NOT NULL REFERENCES projects(id),
        cache_key TEXT NOT NULL CHECK(length(cache_key)=64),
        source_sha256 TEXT NOT NULL CHECK(length(source_sha256)=64),
        result TEXT NOT NULL CHECK(json_valid(result)),
        evidence TEXT NOT NULL CHECK(json_valid(evidence)),
        created_at REAL NOT NULL,
        PRIMARY KEY(project_id,cache_key))''')
    conn.execute('CREATE INDEX graphic_analysis_source ON graphic_analysis_cache(project_id,source_sha256)')
    conn.execute('''CREATE TABLE graphic_analysis_links (
        project_id TEXT NOT NULL, graphic_id TEXT NOT NULL,
        source_version_id TEXT NOT NULL, graphic_revision INTEGER NOT NULL CHECK(graphic_revision>=0),
        cache_key TEXT NOT NULL, created_at REAL NOT NULL,
        PRIMARY KEY(project_id,graphic_id),
        FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
        FOREIGN KEY(project_id,graphic_id,source_version_id)
            REFERENCES project_graphic_versions(project_id,graphic_id,id),
        FOREIGN KEY(project_id,cache_key) REFERENCES graphic_analysis_cache(project_id,cache_key))''')
    graphic_ai_workflow(conn, projects_file)
