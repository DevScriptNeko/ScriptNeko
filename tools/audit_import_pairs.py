"""List old source text saved as translation during import. Read-only, JSON lines."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3


def suspect_pairs(connection):
    """Return possible RC1 collisions, including pairs still in translation memory.

    An intentional translation can match an earlier source. No row is repaired
    or deleted automatically, even if the suspect pair is still in use.
    """
    rows = connection.execute("""
        SELECT d.project_id, d.file_key, e.unit_id, h.entry_id, h.revision, h.edited_at,
               h.new_source_text AS source_text, h.new_text AS target_text,
               e.source_text = h.new_source_text AND e.target_text IS h.new_text AS still_in_entry,
               m.id AS memory_id, m.source_locale, m.target_locale
          FROM translator_editor_history h
          JOIN translator_editor_entries e ON e.id = h.entry_id
          JOIN documents d ON d.id = e.document_id
          JOIN document_import_plans p ON p.document_id = d.id AND p.id = h.operation_id
          LEFT JOIN translator_translation_memory m ON m.project_id = d.project_id
               AND m.source_text = h.new_source_text AND m.target_text = h.new_text
         WHERE h.old_text IS NULL AND h.new_text = h.old_source_text
               AND h.new_source_text != h.old_source_text AND p.applied_result IS NOT NULL
         ORDER BY d.project_id, d.file_key, e.id, h.revision, m.id
    """)
    for row in rows:
        yield dict(row)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Local copy of translator.db")
    args = parser.parse_args(argv)
    try:
        with closing(sqlite3.connect(args.database.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            for pair in suspect_pairs(connection):
                print(json.dumps(pair))
    except (OSError, sqlite3.Error):
        parser.exit(1, "Could not read the selected ScriptNeko database.\n")


if __name__ == "__main__":
    main()
