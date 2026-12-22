"""Report imported translations that match a former source. Read-only, JSON lines."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3


# DocumentTransfers.apply uses a UUID hex plan ID, then appends the batch
# offset for edits after the first 10,000. Do not accept arbitrary prefixes.
_LATER_BATCH = re.compile(r"[0-9a-f]{32}_[1-9][0-9]*0000")
_PLAN_ID = re.compile(r"[0-9a-f]{32}")


def _candidates(connection):
    # No (entry_id, revision) index in RC1. Walk the history in order once
    # and keep only the current entry's former sources while untranslated.
    cursor = connection.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute("""
        SELECT d.project_id, d.file_key, e.unit_id, h.entry_id, h.revision, h.edited_at,
               h.new_source_text AS source_text, h.new_text AS target_text,
               e.source_text = h.new_source_text AND e.target_text IS h.new_text AS still_in_entry,
               h.old_source_text, h.old_text, h.operation_id, p.id AS plan_id,
               p.applied_result IS NOT NULL AS applied
          FROM translator_editor_history h
          JOIN translator_editor_entries e ON e.id = h.entry_id
          JOIN documents d ON d.id = e.document_id
          LEFT JOIN document_import_plans p ON p.document_id = d.id
               AND p.id = substr(h.operation_id, 1, 32)
         WHERE h.old_text IS NULL OR h.new_text IS NULL
         ORDER BY d.project_id, d.file_key, e.id, h.revision
    """)
    entry_id = None
    former = {}
    unverified = {}
    previous_revision = previous_source = None
    for row in rows:
        if entry_id != row["entry_id"] or row["old_text"] is not None:
            former.clear()
            unverified.clear()
            previous_revision = previous_source = None
            entry_id = row["entry_id"]
        operation = row["operation_id"]
        imported = row["applied"] and (operation == row["plan_id"] or _LATER_BATCH.fullmatch(operation))
        source, target = row["source_text"], row["target_text"]
        old_source, revision = row["old_source_text"], row["revision"]
        # A format-4 transfer retains history but leaves plans on the
        # originating document. Only follow a continuous, untranslated
        # chain. An unapplied plan is not evidence of a transferred edit.
        if (not isinstance(previous_revision, int) or revision != previous_revision + 1
                or old_source is None or old_source != previous_source):
            unverified.clear()
        previous_revision, previous_source = revision, source
        if old_source != source and not imported:
            if (row["plan_id"] is None and isinstance(revision, int) and revision > 0
                    and old_source is not None and source is not None
                    and row["old_text"] is None and target is None
                    and (operation is None or _PLAN_ID.fullmatch(operation) or _LATER_BATCH.fullmatch(operation))):
                unverified[old_source] = revision
            else:
                unverified.clear()
        if imported and row["old_text"] is None and source is not None:
            if old_source is not None and source != old_source:
                former[old_source] = revision
            if target and target != source and (target in former or target in unverified):
                pair = dict(row)
                for key in ("old_source_text", "old_text", "operation_id", "plan_id", "applied"):
                    del pair[key]
                pair["category"] = "applied_plans" if target in former else "missing_source_plans"
                # Legacy history permits a NULL revision. A direct change
                # still has a known span, but do not guess a missing distance.
                first, last = former.get(target, unverified.get(target)), revision
                if target == old_source:
                    pair["steps"] = 1
                elif isinstance(first, int) and isinstance(last, int):
                    pair["steps"] = last - first + 1
                else:
                    pair["steps"] = None
                yield pair
        if target is not None:  # an empty translation is also an explicit edit
            former.clear()
            unverified.clear()


def suspect_pairs(connection):
    """Return possible collisions, including pairs still in translation memory.

    Both categories require an applied import on the receiving document for
    the target write. A missing source plan can follow a project transfer
    but does not prove one. Review matches manually, since an intentional
    translation can match an earlier source. No row is repaired or deleted.
    """
    memory = connection.cursor()
    memory.row_factory = None
    project = None
    locales = []
    for pair in _candidates(connection):
        # Use the complete unique memory key instead of scanning the whole
        # project's memory once per suspect entry. An old pair can survive in
        # more than one language combination.
        if project != pair["project_id"]:
            project = pair["project_id"]
            locales = memory.execute("""
                SELECT DISTINCT source_locale, target_locale
                  FROM translator_translation_memory WHERE project_id=?
            """, (project,)).fetchall()
        matches = []
        for source_locale, target_locale in locales:
            result = memory.execute("""
                SELECT id FROM translator_translation_memory
                 WHERE project_id=? AND source_locale=? AND target_locale=? AND source_text=? AND target_text=?
            """, (project, source_locale, target_locale, pair["source_text"], pair["target_text"])).fetchone()
            if result:
                matches.append((result[0], source_locale, target_locale))
        for memory_id, source_locale, target_locale in sorted(matches) or [(None, None, None)]:
            yield dict(pair, memory_id=memory_id, source_locale=source_locale, target_locale=target_locale)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Local copy of translator.db")
    parser.add_argument("--include-text", action="store_true", help="Include private source and translation text")
    args = parser.parse_args(argv)
    try:
        with closing(sqlite3.connect(args.database.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as connection:
            connection.execute("PRAGMA query_only=ON")
            for pair in suspect_pairs(connection):
                if not args.include_text:
                    del pair["source_text"], pair["target_text"]
                print(json.dumps(pair))
    except (OSError, sqlite3.Error):
        parser.exit(1, "Could not read the selected ScriptNeko database.\n")


if __name__ == "__main__":
    main()
