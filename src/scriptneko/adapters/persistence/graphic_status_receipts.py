"""V62 adoption of typed command responses, preserving immutable AI evidence."""
import json


_STATES = {'not_started','in_progress','todo','in_review','approved'}
_REVIEWS = {'draft','in_review','approved','changes_requested'}


def _localization(conn, value, graphic_id, project_id, created_at, version):
    if not isinstance(value, dict) or 'status' not in value or 'locale' not in value:
        return False
    before = dict(value)
    if value['status'] in ('changes_requested','stale') or value.get('stale') is True:
        value['status'] = 'todo'
    if value['status'] not in _STATES:
        return False
    current_id = value.get('current_version_id')
    state, revision = None, None
    if current_id:
        if (isinstance(version, dict) and version.get('id') == current_id
                and version.get('review_state') in _REVIEWS
                and type(version.get('review_revision')) is int):
            state, revision = version['review_state'], version['review_revision']
        else:
            review = conn.execute('''SELECT state,revision FROM project_graphic_reviews
                WHERE project_id=? AND graphic_id=? AND version_id=? AND created_at<=?
                ORDER BY revision DESC LIMIT 1''', (project_id, graphic_id, current_id, created_at)).fetchone()
            # A version begins as draft/0. Today's mutable review clock must
            # never be substituted for the receipt's historical projection.
            state, revision = (review['state'], review['revision']) if review else ('draft', 0)
    value.update(current_review_state=state, current_review_revision=revision)
    return value != before


def _projection(conn, result, project_id, created_at):
    """Only canonical response slots; never descend into prompts or snapshots."""
    if not isinstance(result, dict) or result.get('success') is not True:
        return False
    changed = False
    graphic = result.get('graphic')
    version = result.get('version')
    graphic_id = graphic.get('id') if isinstance(graphic, dict) else None
    if not graphic_id and isinstance(version, dict):
        graphic_id = version.get('graphic_id')
    if isinstance(graphic, dict) and graphic.get('project_id') == project_id:
        if graphic.get('status') in ('changes_requested','stale'):
            graphic['status'] = 'todo'
            changed = True
        changed = _localization(conn, graphic.get('localization'), graphic_id, project_id, created_at, version) or changed
    if graphic_id:
        changed = _localization(conn, result.get('localization'), graphic_id, project_id, created_at, version) or changed
    # Canonical action-batch receipts have an exact host-generated results
    # envelope. Its individual result slots are responses, not model evidence.
    results = result.get('results')
    if isinstance(results, list) and set(result) == {'success','operation_id','results'}:
        for item in results:
            changed = _projection(conn, item, project_id, created_at) or changed
    return changed


def migrate_graphic_status_receipts(conn):
    """Called inside V62's transaction; retain fingerprints and raw evidence."""
    existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('project_graphic_operations','graphic_ai_action_receipts'):
        if table not in existing:
            continue
        rows = conn.execute(f'SELECT actor_id,operation_id,project_id,result,created_at FROM {table}')
        while batch := rows.fetchmany(128):
            for row in batch:
                result = json.loads(row['result'])
                if _projection(conn, result, row['project_id'], row['created_at']):
                    conn.execute(f'UPDATE {table} SET result=? WHERE actor_id=? AND operation_id=?',
                        (json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':')),
                         row['actor_id'],row['operation_id']))
