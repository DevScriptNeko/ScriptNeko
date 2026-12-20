"""V20: rewrite durable plugin inputs once, before API 2 callbacks can run."""
import json


def plugin_identity(conn, projects_file):
    for row in conn.execute('''SELECT b.id,b.snapshot,j.project_id,j.file_key
            FROM translation_batches b JOIN translation_jobs j ON j.id=b.job_id'''):
        snapshot = json.loads(row['snapshot'])
        # Retention may already have removed a terminal batch's request.
        if 'request' not in snapshot:
            continue
        request = snapshot['request']
        request.pop('project', None)
        request['project_id'] = row['project_id']
        request['file_key'] = row['file_key']
        conn.execute('UPDATE translation_batches SET snapshot=? WHERE id=?',
                     (json.dumps(snapshot), row['id']))
    for row in conn.execute('SELECT id,project_id,payload FROM edit_outbox'):
        event = json.loads(row['payload'])
        event.pop('project', None)
        event['project_id'] = row['project_id']
        conn.execute('UPDATE edit_outbox SET payload=? WHERE id=?',
                     (json.dumps(event), row['id']))
