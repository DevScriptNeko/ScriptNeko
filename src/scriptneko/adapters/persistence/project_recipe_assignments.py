"""V21: adopt historical project recipe assignments once, in priority order."""
import json


def _names(metadata):
    # Explicit templates (even empty) had priority over the single-name field.
    value = metadata.get('templates') if 'templates' in metadata else metadata.get('template')
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(name, str) for name in value):
        raise ValueError('Recipe assignments must contain text names')
    # Match the old parser selector's order, whitespace and placeholder rules.
    return list(dict.fromkeys(name.strip() for name in value if name.strip() not in ('', 'TBD')))


def project_recipe_assignments(conn, projects_file):
    from .migrations import MigrationError

    for row in conn.execute('SELECT id,metadata FROM projects WHERE metadata IS NOT NULL ORDER BY id'):
        try:
            metadata = json.loads(row['metadata'])
            if not isinstance(metadata, dict):
                raise ValueError('Project metadata must be an object')
            names = _names(metadata)
        except (ValueError, TypeError) as exc:
            raise MigrationError(f'Invalid recipe assignments for project {row["id"]}; repair the source before retrying V21') from exc
        if 'template' not in metadata and metadata.get('templates') == names:
            continue  # Do not fire project-change triggers for canonical rows.
        metadata.pop('template', None)
        metadata['templates'] = names
        conn.execute('UPDATE projects SET metadata=? WHERE id=?',
                     (json.dumps(metadata, ensure_ascii=False), row['id']))
