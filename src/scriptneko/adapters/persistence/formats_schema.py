"""V4: explicit locales, reviewed imports and export artifact provenance."""

import json
from scriptneko.languages import LanguagePair


def formats_and_locales(conn, projects_file):
    pairs = {}
    for row in conn.execute(
        "SELECT id,metadata FROM projects WHERE metadata IS NOT NULL"
    ).fetchall():
        metadata = json.loads(row["metadata"])
        metadata.setdefault("source_locale", "en")
        metadata.setdefault("target_locale", "pl")
        pair = LanguagePair.from_metadata(metadata)
        pairs[metadata["folder"]] = pair
        metadata.update(source_locale=pair.source, target_locale=pair.target)
        metadata.setdefault(
            "prompt_preset", "legacy_en_pl" if pair == LanguagePair() else "neutral"
        )
        conn.execute(
            "UPDATE projects SET metadata=? WHERE id=?",
            (json.dumps(metadata), row["id"]),
        )
    for action in ("insert", "update", "delete"):
        conn.execute(f"DROP TRIGGER tm_generation_{action}")
    for table, old, fields, unique in (
        (
            "translator_translation_memory",
            "legacy_translation_memory_v3",
            "id INTEGER PRIMARY KEY AUTOINCREMENT, project_folder TEXT NOT NULL, source_text TEXT NOT NULL, target_text TEXT NOT NULL, usage_count INTEGER DEFAULT 1, last_used_at TEXT DEFAULT CURRENT_TIMESTAMP, created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL",
            "source_text",
        ),
        (
            "translator_glossary",
            "legacy_glossary_v3",
            "id INTEGER PRIMARY KEY AUTOINCREMENT, project_folder TEXT NOT NULL, term TEXT NOT NULL, translation TEXT, notes TEXT, created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP",
            "term",
        ),
    ):
        conn.execute(f"ALTER TABLE {table} RENAME TO {old}")
        conn.execute(f"""CREATE TABLE {table} ({fields}, source_locale TEXT NOT NULL DEFAULT 'en', target_locale TEXT NOT NULL DEFAULT 'pl',
            UNIQUE(project_folder,source_locale,target_locale,{unique}))""")
        columns = ",".join(r["name"] for r in conn.execute(f"PRAGMA table_info({old})"))
        conn.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {old}")
        for folder, pair in pairs.items():
            conn.execute(
                f"UPDATE {table} SET source_locale=?,target_locale=? WHERE project_folder=?",
                (pair.source, pair.target, folder),
            )
    for action, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
        conn.execute(f"""CREATE TRIGGER tm_generation_{action.lower()} AFTER {action} ON translator_translation_memory BEGIN
            INSERT INTO tm_generations(project_folder,revision) VALUES ({row}.project_folder,1)
            ON CONFLICT(project_folder) DO UPDATE SET revision=revision+1; END""")
    conn.execute(
        "ALTER TABLE translator_editor_history ADD COLUMN old_source_text TEXT"
    )
    conn.execute(
        "ALTER TABLE translator_editor_history ADD COLUMN new_source_text TEXT"
    )
    conn.execute("""CREATE TABLE document_import_plans (
        id TEXT PRIMARY KEY, actor_key TEXT NOT NULL, document_id TEXT NOT NULL REFERENCES documents(id),
        payload TEXT NOT NULL, applied_result TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE document_baselines (
        document_id TEXT PRIMARY KEY REFERENCES documents(id), source_hash TEXT NOT NULL,
        output_hash TEXT, recipe_hash TEXT NOT NULL, snapshot TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE export_artifacts (
        id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id), source_hash TEXT NOT NULL,
        output_hash TEXT NOT NULL, revisions TEXT NOT NULL, recipe TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
