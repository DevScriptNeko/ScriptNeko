"""Resolve language context using the caller's existing transaction."""

import json
from scriptneko.languages import LanguagePair
from scriptneko.services.edits import EditError


def language_pair(conn, project_id):
    row = conn.execute(
        "SELECT metadata FROM projects WHERE id=? AND metadata IS NOT NULL", (project_id,)
    ).fetchone()
    if not row:
        raise EditError('not_found', 'Project not found')
    return LanguagePair.from_metadata(json.loads(row[0]))
