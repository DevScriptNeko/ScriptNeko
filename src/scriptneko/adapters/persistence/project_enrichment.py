"""Character portraits and staged imports share the core project transaction."""
import json
from time import time

from scriptneko.services.characters import upgrade_characters
from scriptneko.services.projects import ProjectError
from .project_covers import CoverWork
from .speakers import SpeakersRepository


def project_enrichment(connection, projects_file):
    connection.execute('''CREATE TABLE project_context_versions (
        project_id TEXT PRIMARY KEY REFERENCES projects(id), version INTEGER NOT NULL DEFAULT 0 CHECK(version>=0))''')
    connection.execute('INSERT INTO project_context_versions(project_id) SELECT id FROM projects')
    connection.execute('''CREATE TRIGGER project_context_version_create AFTER INSERT ON projects
        BEGIN INSERT INTO project_context_versions(project_id) VALUES (NEW.id); END''')
    connection.execute('''CREATE TRIGGER project_context_version_update AFTER UPDATE OF metadata ON projects
        WHEN NEW.metadata IS NOT OLD.metadata BEGIN
        UPDATE project_context_versions SET version=version+1 WHERE project_id=NEW.id; END''')
    connection.execute('''CREATE TABLE character_portraits (
        project_id TEXT NOT NULL REFERENCES projects(id), character_id TEXT NOT NULL,
        version INTEGER NOT NULL CHECK(typeof(version)='integer' AND version>0), content BLOB, mime TEXT, digest TEXT,
        PRIMARY KEY(project_id,character_id),
        CHECK ((content IS NULL AND mime IS NULL AND digest IS NULL) OR
               (typeof(content)='blob' AND length(content) BETWEEN 1 AND 5242880 AND
                mime IN ('image/png','image/jpeg','image/webp','image/gif') AND length(digest)=64 AND
                digest NOT GLOB '*[^0-9a-f]*')))''')
    connection.execute('''CREATE TABLE character_portrait_operations (
        actor_id INTEGER NOT NULL REFERENCES translator_users(id), operation_id TEXT NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id), fingerprint TEXT NOT NULL,
        result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_id,operation_id))''')
    connection.execute('''CREATE TABLE project_enrichment_previews (
        id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES translator_users(id),
        project_id TEXT NOT NULL REFERENCES projects(id), plugin_id TEXT NOT NULL,
        base_revision TEXT NOT NULL, plan TEXT NOT NULL, public TEXT NOT NULL,
        expires_at REAL NOT NULL)''')
    connection.execute('''CREATE TABLE project_enrichment_assets (
        preview_id TEXT NOT NULL REFERENCES project_enrichment_previews(id) ON DELETE CASCADE,
        asset_key TEXT NOT NULL, content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 5242880),
        mime TEXT NOT NULL, digest TEXT NOT NULL, source_url TEXT NOT NULL,
        PRIMARY KEY(preview_id,asset_key))''')
    connection.execute('''CREATE TABLE project_enrichment_provenance (
        project_id TEXT NOT NULL REFERENCES projects(id), namespace TEXT NOT NULL,
        source_id TEXT NOT NULL, source TEXT NOT NULL, baseline TEXT NOT NULL,
        imported_at REAL NOT NULL, PRIMARY KEY(project_id,namespace,source_id))''')
    connection.execute('''CREATE TABLE project_enrichment_operations (
        actor_id INTEGER NOT NULL REFERENCES translator_users(id), operation_id TEXT NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id), fingerprint TEXT NOT NULL,
        result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_id,operation_id))''')
    connection.execute('''CREATE TABLE character_migration_reports (
        project_id TEXT NOT NULL REFERENCES projects(id), kind TEXT NOT NULL,
        evidence TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    connection.execute('''CREATE TABLE character_portrait_adoptions (
        project_id TEXT PRIMARY KEY REFERENCES projects(id), evidence TEXT NOT NULL,
        completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    # Configuration and character ownership migrate together; no alternate read path.
    for row in connection.execute('SELECT id,metadata FROM projects WHERE metadata IS NOT NULL').fetchall():
        metadata = json.loads(row['metadata'])
        before = metadata.get('_configuration')
        if isinstance(before, dict) and before.get('version') == 2:
            try:
                if set(before) != {'version', 'prompt', 'characters'}:
                    raise ProjectError('invalid', 'Invalid previous context fields')
                rows = upgrade_characters(row['id'], before['characters'])
                from scriptneko.services.project_configuration import validate_content
                validate_content(dict(prompt=before['prompt'], characters=rows, story_context='', glossary=[], prompt_mode='default'))
            except (ProjectError, KeyError, TypeError, UnicodeError) as error:
                # Preserve previously blocked projects without disabling healthy ones.
                connection.execute('INSERT INTO character_migration_reports(project_id,kind,evidence) VALUES (?,?,?)',
                                   (row['id'], 'invalid_character_context', json.dumps(dict(reason=getattr(error, 'code', type(error).__name__)))))
                continue
            metadata['_configuration'] = dict(version=3, prompt=before['prompt'], characters=rows, story_context='')
            connection.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(metadata, ensure_ascii=False), row['id']))
            ambiguous = [char['id'] for char in rows if not char['speakers']]
            if ambiguous:
                connection.execute('INSERT INTO character_migration_reports(project_id,kind,evidence) VALUES (?,?,?)',
                                   (row['id'], 'ambiguous_speaker_mapping', json.dumps(ambiguous)))


class PortraitRepository:
    def __init__(self, connection):
        self.connection = connection

    def get(self, project_id, character_id, *, content=False):
        fields = '*' if content else 'project_id,character_id,version,mime,digest,length(content) AS size'
        row = self.connection.execute(f'SELECT {fields} FROM character_portraits WHERE project_id=? AND character_id=?',
                                      (project_id, character_id)).fetchone()
        return dict(row) if row else None

    def list(self, project_id):
        return [dict(row) for row in self.connection.execute(
            'SELECT character_id,version,mime,digest,length(content) AS size FROM character_portraits WHERE project_id=? ORDER BY character_id',
            (project_id,))]

    def set(self, project_id, character_id, version, data, mime, digest):
        self.connection.execute('''INSERT INTO character_portraits(project_id,character_id,version,content,mime,digest)
            VALUES (?,?,?,?,?,?) ON CONFLICT(project_id,character_id) DO UPDATE SET
            version=excluded.version,content=excluded.content,mime=excluded.mime,digest=excluded.digest''',
            (project_id, character_id, version, data, mime, digest))

    def operation(self, actor_id, operation_id):
        row = self.connection.execute('SELECT * FROM character_portrait_operations WHERE actor_id=? AND operation_id=?',
                                      (actor_id, operation_id)).fetchone()
        return dict(row) if row else None

    def finish(self, actor_id, operation_id, project_id, fingerprint, result):
        self.connection.execute('INSERT INTO character_portrait_operations(actor_id,operation_id,project_id,fingerprint,result) VALUES (?,?,?,?,?)',
                                (actor_id, operation_id, project_id, fingerprint, json.dumps(result)))


class EnrichmentRepository:
    def __init__(self, connection):
        self.connection = connection

    def provenance(self, project_id):
        return [dict(namespace=row['namespace'], source_id=row['source_id'], source=json.loads(row['source']),
                     baseline=json.loads(row['baseline']), imported_at=row['imported_at']) for row in self.connection.execute(
            'SELECT * FROM project_enrichment_provenance WHERE project_id=? ORDER BY namespace,source_id', (project_id,))]

    def save_provenance(self, project_id, source, baseline):
        self.connection.execute('''INSERT INTO project_enrichment_provenance(project_id,namespace,source_id,source,baseline,imported_at)
            VALUES (?,?,?,?,?,?) ON CONFLICT(project_id,namespace,source_id) DO UPDATE SET
            source=excluded.source,baseline=excluded.baseline,imported_at=excluded.imported_at''',
            (project_id, source['namespace'], source['id'], json.dumps(source), json.dumps(baseline), time()))
        # Provenance changes ownership/conflict rules even when approved core
        # values stay equal. Share the monotonic project clock with metadata so
        # stale reviewed plans cannot replace a newer import's protection rules.
        self.connection.execute('UPDATE project_context_versions SET version=version+1 WHERE project_id=?', (project_id,))

    def prune(self):
        self.connection.execute('DELETE FROM project_enrichment_previews WHERE expires_at<?', (time(),))

    def stage(self, preview_id, actor_id, project_id, plugin_id, base_revision, plan, public, expiry, assets):
        self.prune()
        count = self.connection.execute('SELECT count(*) FROM project_enrichment_previews WHERE actor_id=?', (actor_id,)).fetchone()[0]
        if count >= 20:
            from scriptneko.services.edits import EditError
            raise EditError('too_large', 'At most 20 pending project imports per user')
        pending_bytes = self.connection.execute('''SELECT COALESCE(sum(length(a.content)),0)
            FROM project_enrichment_assets a JOIN project_enrichment_previews p ON p.id=a.preview_id
            WHERE p.actor_id=?''', (actor_id,)).fetchone()[0]
        global_bytes = self.connection.execute('SELECT COALESCE(sum(length(content)),0) FROM project_enrichment_assets').fetchone()[0]
        added = sum(len(asset['data']) for asset in assets.values())
        if pending_bytes + added > 128 * 1024 * 1024 or global_bytes + added > 512 * 1024 * 1024:
            from scriptneko.services.edits import EditError
            raise EditError('too_large', 'Pending import image storage is full; apply or wait for previews to expire')
        self.connection.execute('INSERT INTO project_enrichment_previews VALUES (?,?,?,?,?,?,?,?)',
                                (preview_id, actor_id, project_id, plugin_id, base_revision, json.dumps(plan), json.dumps(public), expiry))
        for key, asset in assets.items():
            self.connection.execute('INSERT INTO project_enrichment_assets VALUES (?,?,?,?,?,?)',
                                    (preview_id, key, asset['data'], asset['mime'], asset['digest'], asset['source_url']))

    def preview(self, preview_id):
        row = self.connection.execute('SELECT * FROM project_enrichment_previews WHERE id=?', (preview_id,)).fetchone()
        return dict(row) if row else None

    def assets(self, preview_id):
        return {row['asset_key']: dict(row) for row in self.connection.execute('SELECT * FROM project_enrichment_assets WHERE preview_id=?', (preview_id,))}

    def operation(self, actor_id, operation_id):
        row = self.connection.execute('SELECT * FROM project_enrichment_operations WHERE actor_id=? AND operation_id=?',
                                      (actor_id, operation_id)).fetchone()
        return dict(row) if row else None

    def finish(self, actor_id, operation_id, project_id, fingerprint, result):
        self.connection.execute('INSERT INTO project_enrichment_operations(actor_id,operation_id,project_id,fingerprint,result) VALUES (?,?,?,?,?)',
                                (actor_id, operation_id, project_id, fingerprint, json.dumps(result)))


class EnrichmentWork(CoverWork):
    def __enter__(self):
        super().__enter__()
        self.speakers = SpeakersRepository(self.connection)
        self.portraits = PortraitRepository(self.connection)
        self.enrichment = EnrichmentRepository(self.connection)
        return self
