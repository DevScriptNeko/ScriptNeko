"""Read-only AI worker leases and canonical dialogue identities for presence."""
import json

from .sqlite import UnitOfWork


class AiTeamPresenceRepository:
    def __init__(self, connection):
        self.connection = connection

    def active(self, now, project_id=None):
        query = """SELECT r.id,r.project_id,r.kind,r.document_id,r.snapshot,r.source,a.role,d.file_key,
            wi.graphic_id AS active_graphic_id
            FROM ai_team_runs r JOIN ai_team_attempts a ON a.run_id=r.id
            LEFT JOIN ai_team_graphic_workflow_items wi ON wi.run_id=r.id AND wi.attempt_id=a.id AND wi.state='running'
            LEFT JOIN documents d ON d.id=r.document_id AND d.project_id=r.project_id
            JOIN projects p ON p.id=r.project_id
            JOIN translator_users u ON u.id=r.actor_id
            WHERE r.state='running' AND r.lease_owner IS NOT NULL AND r.lease_until>?
            AND r.control_request IS NULL AND a.state IN ('dispatching','received')
            AND p.metadata IS NOT NULL AND u.is_active=1 AND u.role='admin'
            AND (COALESCE(json_extract(r.source,'$.workflow'),'')!='graphics_localization'
                 OR json_extract(p.metadata,'$._graphics_ai.enabled')=1)
            AND ((r.kind='dialogues' AND d.id IS NOT NULL) OR
                 (r.kind='graphics' AND json_extract(p.metadata,'$.allow_graphics')=1))"""
        parameters = [now]
        if project_id is not None:
            query += ' AND r.project_id=?'
            parameters.append(project_id)
        result = []
        for row in self.connection.execute(query+' ORDER BY r.id,a.number DESC LIMIT 60', parameters):
            value = dict(row)
            value['snapshot'] = json.loads(value['snapshot'])
            value['source'] = json.loads(value['source'])
            result.append(value)
        image_query = """SELECT r.id,r.project_id,r.kind,r.document_id,r.snapshot,r.source,
            'graphic_editor' AS role,NULL AS file_key,wi.graphic_id AS active_graphic_id
            FROM ai_team_graphic_workflow_items wi
            JOIN ai_team_runs r ON r.id=wi.run_id AND r.project_id=wi.project_id
            JOIN graphic_image_edits j ON j.id=wi.image_job_id
            JOIN projects p ON p.id=r.project_id
            JOIN translator_users u ON u.id=r.actor_id
            WHERE wi.stage='edit' AND wi.state='waiting' AND j.state='running'
            AND j.lease_owner IS NOT NULL AND j.lease_until>?
            AND r.state IN ('queued','running') AND r.control_request IS NULL
            AND json_extract(r.source,'$.workflow')='graphics_localization'
            AND json_extract(p.metadata,'$.allow_graphics')=1
            AND json_extract(p.metadata,'$._graphics_ai.enabled')=1 AND u.is_active=1 AND u.role='admin'"""
        if project_id is not None:
            image_query += ' AND r.project_id=?'
        for row in self.connection.execute(image_query+' ORDER BY r.id,wi.position LIMIT 60', parameters):
            value=dict(row)
            value['snapshot']=json.loads(value['snapshot'])
            value['source']=json.loads(value['source'])
            result.append(value)
        return result

    def entries(self, project_id, document_id, identities):
        if not identities:
            return []
        rows = self.connection.execute('''SELECT e.id FROM translator_editor_entries e
            JOIN documents d ON d.id=e.document_id WHERE d.project_id=? AND d.id=?
            AND e.id IN ('''+','.join('?' for _ in identities)+') ORDER BY e.id',
            (project_id, document_id, *identities))
        return [row['id'] for row in rows]

    def graphics(self,project_id,identities):
        if not identities:return []
        return [row['id'] for row in self.connection.execute(
            'SELECT id FROM project_graphics WHERE project_id=? AND purged=0 AND archived=0 AND id IN ('+
            ','.join('?' for _ in identities)+') ORDER BY id',(project_id,*identities))]


class AiTeamPresenceWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.ai_presence = AiTeamPresenceRepository(self.connection)
        return self
