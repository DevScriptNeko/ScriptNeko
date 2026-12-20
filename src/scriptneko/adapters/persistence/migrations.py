"""Append-only schema migrations, atomic across all pending versions.

Run on an installation backup before deployment. No migration opens game files
or drops historical tables. Unknown/newer or incomplete ledgers fail closed.
"""
from dataclasses import dataclass
from .package_people import package_people
from .package_transfers import package_transfers
from hashlib import sha256
import json
import re
from pathlib import Path
import sqlite3
from uuid import uuid4

from scriptneko.settings import ProjectSettings
from .sqlite import connect
from .native_graphic_preview_schema import native_graphic_previews
from .video_subtitles import video_subtitles
from .mcp_oauth_schema import mcp_oauth, mcp_oauth_scopes
from .glossary_commands_schema import glossary_term_commands
from .ai_team_schema import ai_team
from .ai_team_coordinator_schema import ai_team_coordinator
from .ai_team_autonomous_schema import ai_team_autonomous
from .graphics_ai_automation_schema import graphics_ai_automation
from .graphics_ai_project_languages_schema import graphics_ai_project_languages
from .dialogue_tags_schema import dialogue_tags
from .ai_assistant_schema import ai_assistant, assistant_navigation
from .character_gender_schema import character_gender_checks
from .support_diagnostics_schema import support_diagnostics
from .ai_assistant_limits_schema import ai_assistant_limits
from .graphics_permissions_schema import graphics_permissions
from .project_graphics_schema import project_graphics
from .graphic_work_status_schema import graphic_work_status
from .graphic_version_deletions_schema import graphic_version_deletions
from .module_access_schema import module_access
from .legacy_schema import SCHEMA
from .edits_schema import edit_revisions
from .formats_schema import formats_and_locales
from .jobs_schema import durable_jobs
from .job_submissions import job_submissions
from .discussion_schema import comment_operations
from .tasks_schema import task_operations
from .file_groups_schema import file_group_operations
from .file_workflow_schema import file_workflow_operations
from .dialogue_queries_schema import dialogue_query_revision
from .attachments_schema import attachment_operations
from .chat_schema import chat_commands
from .job_controls_schema import job_controls
from .queue_controls import queue_controls
from .queue_starts import queue_starts, queue_project_scopes
from .job_retention import job_retention
from .task_reads import task_reads
from .plugin_identity import plugin_identity
from .project_recipe_assignments import project_recipe_assignments
from .recipe_definitions import recipe_definitions
from .json_recipe_schema import json_recipe_mappings
from .queue_baselines import queue_baselines
from .context_adoption import context_adoption
from .avatar_adoption import avatar_adoption
from .project_identity_migration import project_access_identity
from .document_identity_schema import document_identity
from .file_resource_identity_schema import file_resource_identity
from .collaboration_identity_schema import collaboration_identity
from .job_identity_schema import job_identity
from .query_snapshot_schema import restore_attachment_query_clocks
from .task_workspace_schema import task_workspace
from .task_attachments_schema import task_attachments
from .task_post_media import task_post_media
from .project_covers import project_covers
from .project_enrichment import project_enrichment
from .translation_exchange_schema import translation_attempt_exchanges
from .translation_batch_schema import translation_batch_numbers
from .task_polls_schema import task_polls
from .task_entry_schema import task_entry_index
from .prompt_layers_schema import prompt_layers
from .notification_feed_schema import notification_feed_index
from .attachment_capacity_schema import attachment_capacity
from .project_automation_schema import project_automation


class MigrationError(RuntimeError):
    pass


def graphics_module(conn, projects_file):
    graphics_permissions(conn, projects_file)
    project_graphics(conn, projects_file)
    from .graphics_notifications_schema import graphics_notifications
    graphics_notifications(conn)
    conn.execute("ALTER TABLE ai_assistant_turns ADD COLUMN graphics_proposals TEXT NOT NULL DEFAULT '[]'")
    from .package_people import ATTRIBUTABLE_FIELDS
    for table in ATTRIBUTABLE_FIELDS:
        if table.startswith('project_graphic') or table == 'task_graphic_links':
            conn.execute(f'''CREATE TRIGGER package_attribution_delete_{table} AFTER DELETE ON {table}
                BEGIN DELETE FROM package_attributions WHERE table_name='{table}' AND row_id=CAST(OLD.id AS TEXT); END''')


def graphics_ai_full(conn,projects_file):
    from .graphics_ai_permission_schema import graphics_ai_permissions
    from .graphics_ai_operations_schema import graphics_ai_operations
    from .ai_team_graphics_schema import ai_team_graphics
    from .ai_assistant_schema import assistant_graphics_actions
    from .graphic_image_edits_schema import graphic_image_edits
    graphics_ai_permissions(conn,projects_file)
    graphics_ai_operations(conn,projects_file)
    ai_team_graphics(conn,projects_file)
    assistant_graphics_actions(conn,projects_file)
    graphic_image_edits(conn,projects_file)


def statements(conn, script):
    # executescript implicitly commits; never use it inside a migration.
    statement = ''
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ''
    if statement.strip():
        raise MigrationError('Incomplete migration SQL')


def legacy_baseline(conn, projects_file):
    statements(conn, SCHEMA)
    columns = [
        ('translator_editor_entries', 'last_edited_ip', 'TEXT'),
        ('translator_editor_history', 'ip_address', 'TEXT'),
        ('translator_editor_file_status', 'pipeline_status', "TEXT DEFAULT 'untranslated'"),
        ('translator_editor_entries', 'lock_note', 'TEXT'),
        ('translator_editor_entries', 'entry_status', "TEXT DEFAULT 'untranslated'"),
        ('translator_tasks', 'category', "TEXT DEFAULT 'other'"),
        ('translator_editor_sync_meta', 'template_sig', "TEXT DEFAULT ''"),
    ]
    for table, column, definition in columns:
        existing = {row['name'] for row in conn.execute(f'PRAGMA table_info({table})')}
        if column not in existing:
            conn.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
            # Only installations that did not yet have statuses need a backfill.
            # Existing explicit "untranslated" decisions must survive upgrade.
            if column == 'entry_status':
                conn.execute("""UPDATE translator_editor_entries SET entry_status='translated'
                    WHERE target_text IS NOT NULL AND target_text != ''""")


def project_catalog(conn, projects_file):
    conn.execute('''CREATE TABLE projects (
        id TEXT PRIMARY KEY, folder TEXT NOT NULL UNIQUE,
        storage_key TEXT NOT NULL UNIQUE, metadata TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE documents (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        file_key TEXT NOT NULL, UNIQUE(project_id, file_key))''')
    conn.execute('''CREATE TABLE legacy_imports (
        name TEXT PRIMARY KEY, sha256 TEXT NOT NULL, imported_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
    path = Path(projects_file) if projects_file else None
    if path and path.exists():
        raw = path.read_bytes()
        try:
            data = json.loads(raw.decode('utf-8-sig'))
            records = data['projects']
            if not isinstance(records, list):
                raise ValueError('Projects must be a list')
            for record in records:
                ProjectSettings.parse(record)
                conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             (uuid4().hex, record['folder'], record['folder'].casefold(), json.dumps(record, ensure_ascii=False)))
        except (KeyError, ValueError, TypeError, sqlite3.IntegrityError) as exc:
            raise MigrationError('Project configuration is unreadable or contains duplicate storage folders') from exc
        conn.execute('INSERT INTO legacy_imports(name,sha256) VALUES (?,?)', ('projects.json', sha256(raw).hexdigest()))
    else:
        conn.execute('INSERT INTO legacy_imports(name,sha256) VALUES (?,?)', ('projects.json', 'absent'))

    # Adopt orphan references too, without making removed projects visible again.
    # Only host-owned tables. Unrelated extension tables are never interpolated.
    tables = re.findall(r'CREATE TABLE IF NOT EXISTS (translator_\w+)', SCHEMA)
    for table in tables:
        columns = {r['name'] for r in conn.execute(f'PRAGMA table_info("{table}")')}
        if 'project_folder' not in columns:
            continue
        for row in conn.execute(f'SELECT DISTINCT project_folder FROM "{table}" WHERE project_folder IS NOT NULL'):
            folder = row['project_folder']
            ProjectSettings.parse({'folder': folder})
            conn.execute('INSERT INTO projects(id,folder,storage_key) SELECT ?,?,? WHERE NOT EXISTS (SELECT 1 FROM projects WHERE folder=?)',
                         (uuid4().hex, folder, folder.casefold(), folder))
        file_columns = ['file_key'] if 'file_key' in columns else []
        if table == 'translator_dialogue_files':
            file_columns = ['filename']
        elif table == 'translator_dialogues':
            file_columns = ['source_file', 'target_file']
        for column in file_columns:
            conn.execute(f'''INSERT OR IGNORE INTO documents(id,project_id,file_key)
                SELECT lower(hex(randomblob(16))),p.id,t.{column} FROM "{table}" t
                JOIN projects p ON p.folder=t.project_folder
                WHERE t.{column} IS NOT NULL AND t.{column} != '' GROUP BY p.id,t.{column}''')

    # Review history/comment keys carry their project prefix in the same column.
    # Keep malformed historical keys intact in their original table; they cannot
    # be safely assigned to a document without an explicit reconciliation.
    for table in ('translator_edit_history', 'translator_comments'):
        for row in conn.execute(f'SELECT DISTINCT file_key FROM {table}'):
            parts = row['file_key'].replace('\\', '/').split('/', 1)
            if len(parts) != 2 or not all(parts):
                continue
            folder, key = parts
            ProjectSettings.parse({'folder': folder})
            conn.execute('INSERT INTO projects(id,folder,storage_key) SELECT ?,?,? WHERE NOT EXISTS (SELECT 1 FROM projects WHERE folder=?)',
                         (uuid4().hex, folder, folder.casefold(), folder))
            conn.execute('INSERT OR IGNORE INTO documents(id,project_id,file_key) SELECT ?,id,? FROM projects WHERE folder=?',
                         (uuid4().hex, key, folder))

    # Legacy writers still use folder/file keys until E04/E05. Maintain identity
    # in the SAME transaction, including newly imported editor documents.
    conn.execute('''CREATE TRIGGER editor_document_identity AFTER INSERT ON translator_editor_entries
        BEGIN
          INSERT INTO projects(id,folder,storage_key)
            SELECT lower(hex(randomblob(16))),NEW.project_folder,storage_key(NEW.project_folder)
            WHERE NOT EXISTS (SELECT 1 FROM projects WHERE folder=NEW.project_folder);
          INSERT OR IGNORE INTO documents(id,project_id,file_key)
            SELECT lower(hex(randomblob(16))),id,NEW.file_key FROM projects WHERE folder=NEW.project_folder;
        END''')


def browser_sessions(conn, projects_file):
    conn.execute("""CREATE TABLE browser_sessions (
        token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES translator_users(id),
        stamp TEXT NOT NULL, login_key TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0,1)))""")
    conn.execute('CREATE INDEX browser_sessions_user ON browser_sessions(user_id)')
    conn.execute('CREATE INDEX browser_sessions_expiry ON browser_sessions(expires_at)')
    conn.execute("""CREATE TRIGGER revoke_browser_credentials AFTER UPDATE OF password_hash,is_active ON translator_users
        WHEN NEW.is_active=0 OR NEW.password_hash!=OLD.password_hash
        BEGIN UPDATE browser_sessions SET revoked=1 WHERE user_id=NEW.id; END""")


def graphic_capacity_indexes(conn, _):
    # Count physical bytes once per blob, logical bytes once per retained
    # version. Neither aggregate needs to read pages containing image data.
    conn.execute("CREATE INDEX graphic_install_size ON project_graphic_blobs(size)")
    conn.execute("""CREATE INDEX graphic_project_size
                    ON project_graphic_versions(project_id,size,blob_id)
                    WHERE blob_id IS NOT NULL""")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: object
    rebuild_foreign_keys: bool = False


MIGRATIONS = (
    Migration(1, 'legacy-baseline', legacy_baseline),
    Migration(2, 'project-document-catalog', project_catalog),
    Migration(3, 'conditional-edits-and-outbox', edit_revisions),
    Migration(4, 'formats-locales-and-transfer-plans', formats_and_locales),
    Migration(5, 'durable-translation-jobs', durable_jobs),
    Migration(6, 'comment-operation-receipts', comment_operations),
    Migration(7, 'task-revisions-receipts-notification-targets', task_operations),
    Migration(8, 'file-group-revisions-and-receipts', file_group_operations),
    Migration(9, 'file-workflow-revisions-and-receipts', file_workflow_operations),
    Migration(10, 'dialogue-query-revision', dialogue_query_revision),
    Migration(11, 'attachment-operations-and-cleanup', attachment_operations),
    Migration(12, 'chat-commands-and-delivery', chat_commands),
    Migration(13, 'revocable-browser-sessions', browser_sessions),
    Migration(14, 'job-control-revisions-and-receipts', job_controls),
    Migration(15, 'job-submission-receipts', job_submissions),
    Migration(16, 'queue-pause-receipts', queue_controls),
    Migration(17, 'queue-start-manifests-and-fence', queue_starts),
    Migration(18, 'job-retention-receipts', job_retention),
    Migration(19, 'task-read-state-and-pagination', task_reads),
    Migration(20, 'canonical-plugin-project-identity', plugin_identity),
    Migration(21, 'canonical-project-recipe-assignments', project_recipe_assignments),
    Migration(22, 'canonical-recipe-definitions', recipe_definitions),
    Migration(23, 'durable-initial-translation-state', queue_baselines),
    Migration(24, 'project-context-adoption-evidence', context_adoption),
    Migration(25, 'durable-avatar-adoption', avatar_adoption),
    Migration(26, 'canonical-project-access-and-roles', project_access_identity),
    Migration(27, 'canonical-document-dialogue-and-history', document_identity, rebuild_foreign_keys=True),
    Migration(28, 'canonical-file-resources-and-translation-memory', file_resource_identity, rebuild_foreign_keys=True),
    Migration(29, 'canonical-collaboration-and-attachment-identity', collaboration_identity, rebuild_foreign_keys=True),
    Migration(30, 'canonical-translation-job-document-identity', job_identity, rebuild_foreign_keys=True),
    Migration(31, 'restore-attachment-query-snapshot-clocks', restore_attachment_query_clocks),
    Migration(32, 'task-workspace-metadata-and-activity', task_workspace),
    Migration(33, 'transactional-task-file-attachments', task_attachments),
    Migration(34, 'immutable-project-queue-command-scopes', queue_project_scopes),
    Migration(35, 'atomic-project-cover-images', project_covers),
    Migration(36, 'canonical-characters-and-project-enrichment', project_enrichment),
    Migration(37, 'translation-attempt-exchanges', translation_attempt_exchanges),
    Migration(38, 'durable-translation-batch-numbers', translation_batch_numbers),
    Migration(39, 'task-polls-and-account-votes', task_polls),
    Migration(40, 'translation-prompt-layers', prompt_layers),
    Migration(41, 'dialogue-linked-task-index', task_entry_index),
    Migration(42, 'portable-historical-participants', package_people, rebuild_foreign_keys=True),
    Migration(43, 'durable-project-package-transfers', package_transfers),
    Migration(44, 'task-post-media-and-reactions', task_post_media, rebuild_foreign_keys=True),
    Migration(45, 'notification-feed-keyset-index', notification_feed_index),
    Migration(46, 'transactional-project-attachment-capacity', attachment_capacity),
    Migration(47, 'mcp-oauth-account-project-consent', mcp_oauth),
    Migration(48, 'mcp-oauth-explicit-write-scopes', mcp_oauth_scopes),
    Migration(49, 'durable-glossary-term-commands', glossary_term_commands),
    Migration(50, 'bounded-ai-team-proposals-and-attempts', ai_team),
    Migration(51, 'project-dialogue-tags-and-assignment-history', dialogue_tags),
    Migration(52, 'private-bounded-ai-assistant-conversations', ai_assistant),
    Migration(53, 'private-support-diagnostics-and-paid-test-receipts', support_diagnostics),
    Migration(54, 'ai-assistant-member-grants-and-durable-token-reservations', ai_assistant_limits),
    Migration(55, 'project-graphics-localizations-and-distinct-editing-roles', graphics_module, rebuild_foreign_keys=True),
    Migration(56, 'full-graphics-ai-actions-and-image-editing', graphics_ai_full, rebuild_foreign_keys=True),
    Migration(57, 'optional-model-ai-team-coordinator', ai_team_coordinator, rebuild_foreign_keys=True),
    Migration(58, 'autonomous-ai-team-outcomes-and-retained-review-history', ai_team_autonomous, rebuild_foreign_keys=True),
    Migration(59, 'graphics-ai-automation-and-original-text-analysis-cache', graphics_ai_automation, rebuild_foreign_keys=True),
    Migration(60, 'graphics-ai-project-owned-languages-and-inert-history', graphics_ai_project_languages),
    Migration(61, 'canonical-json-tree-recipe-mappings', json_recipe_mappings),
    Migration(62, 'canonical-graphic-work-status-and-review-evidence', graphic_work_status, rebuild_foreign_keys=True),
    Migration(63, 'retained-localized-graphic-version-deletions', graphic_version_deletions),
    Migration(64, 'restrictive-account-and-project-module-access', module_access),
    Migration(65, 'durable-bounded-project-automation', project_automation),
    Migration(66, 'private-assistant-project-navigation', assistant_navigation),
    Migration(67, 'private-character-grammar-checks', character_gender_checks),
    Migration(68, 'durable-native-graphic-previews', native_graphic_previews),
    Migration(69, 'project-video-subtitles', video_subtitles),
    Migration(70, 'graphic-capacity-covering-indexes', graphic_capacity_indexes),
)


def migrate(path, *, projects_file=None, migrations=MIGRATIONS):
    conn = connect(path)
    try:
        # Larger pages reduce overflow-page I/O for native graphics. Only
        # choose the layout for a new database, never rewrite an installation.
        if conn.execute('PRAGMA page_count').fetchone()[0] == 0:
            conn.execute('PRAGMA page_size=32768')
        # SQLite's generalized table rebuild must not execute cascading deletes
        # against a parent that is about to be replaced. This private migration
        # connection alone suspends FK enforcement, before any transaction.
        rebuild = any(m.rebuild_foreign_keys for m in migrations)
        if rebuild:
            conn.execute('PRAGMA foreign_keys=OFF')
            if conn.execute('PRAGMA foreign_keys').fetchone()[0] != 0:
                raise MigrationError('Cannot enter the isolated table rebuild transaction')
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('''CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        applied = [(r['version'], r['name']) for r in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
        expected = [(m.version, m.name) for m in migrations]
        if [m.version for m in migrations] != list(range(1, len(migrations) + 1)):
            raise MigrationError('Migration registry is not contiguous')
        if applied != expected[:len(applied)] or len(applied) > len(expected):
            raise MigrationError('Database schema is newer than this application or migration ledger is inconsistent')
        for migration in migrations[len(applied):]:
            migration.apply(conn, projects_file)
            conn.execute('INSERT INTO schema_migrations(version,name) VALUES (?,?)', (migration.version, migration.name))
        if rebuild and len(applied) < len(migrations):
            if conn.execute('PRAGMA foreign_key_check').fetchone():
                raise MigrationError('Table rebuild foreign key check failed; the database and migration ledger were rolled back')
        conn.commit()
        # WAL cannot be changed while a transaction is active.
        conn.execute('PRAGMA journal_mode=WAL')
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    return len(migrations) - len(applied)


def verify_legacy_config(path, projects_file):
    """Retained JSON is evidence, never a second writer after adoption."""
    with connect(path) as conn:
        row = conn.execute("SELECT sha256 FROM legacy_imports WHERE name='projects.json'").fetchone()
    raw_path = Path(projects_file)
    actual = sha256(raw_path.read_bytes()).hexdigest() if raw_path.exists() else 'absent'
    if row and row['sha256'] != actual:
        raise MigrationError('projects.json changed after database adoption; restore the imported copy or explicitly reconcile it before starting')
