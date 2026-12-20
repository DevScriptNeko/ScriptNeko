"""Synthetic memory rows; production writes belong to EditService transactions."""
from fixture_data import fixture_project_id
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.languages import language_pair
from fixture_data import current_runtime
from scriptneko.services.edits import Actor


def seed_memory(folder, source, target, *, path=None):
    path = path or current_runtime().paths.database
    with connect(path) as conn:
        project = conn.execute('SELECT id FROM projects WHERE folder=?', (folder,)).fetchone()
        if project is None:
            raise ValueError('Missing fixture project')
        project_id = project['id']
        pair = language_pair(conn, project_id)
        conn.execute('''INSERT INTO translator_translation_memory
            (project_id,source_text,target_text,source_locale,target_locale) VALUES (?,?,?,?,?)
            ON CONFLICT(project_id,source_locale,target_locale,source_text) DO UPDATE SET
            target_text=excluded.target_text,usage_count=usage_count+1,last_used_at=CURRENT_TIMESTAMP''',
            (project_id, source, target, pair.source, pair.target))


def suggest_memory(folder, source):
    runtime = current_runtime()
    project = runtime.projects.get(1, fixture_project_id(runtime, folder))
    return runtime.translation_memory.suggest(Actor(1), project['id'], {'source': source})['suggestions']
