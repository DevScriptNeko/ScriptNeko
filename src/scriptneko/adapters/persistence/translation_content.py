"""Saved translation evidence shared by the catalogue and project dashboard.

This predicate is evaluated inside SQLite; readers receive counts rather than
dialogue payloads. A copied source, NULL, or an empty target is not a translation.
The existing catalogue deliberately treats non-empty whitespace as saved text.
"""

TRANSLATED_ENTRY_SQL = (
    "e.target_text IS NOT NULL AND e.target_text!='' "
    "AND e.target_text!=e.source_text"
)
