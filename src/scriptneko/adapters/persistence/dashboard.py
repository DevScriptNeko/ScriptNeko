"""Consistent account, project visibility, job and historical progress reads."""

import json
from .sqlite import UnitOfWork
from .projects import ProjectsRepository
from .jobs import JobRepository
from .translation_content import TRANSLATED_ENTRY_SQL


class DashboardRepository:
    def __init__(self, connection):
        self.connection = connection

    def actor(self, user_id):
        row = self.connection.execute(
            "SELECT id,username,role,is_active FROM translator_users WHERE id=?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None

    def projects(self, user_id):
        return ProjectsRepository(self.connection).list(user_id, -1, 0)[0]

    def modules(self, user_id, projects):
        from scriptneko.domain.module_access import MODULES, PROJECT_MODULES, LEGACY_FLAGS, decode_modules
        row = self.connection.execute('''SELECT u.role,u.is_active,a.modules FROM translator_users u
            LEFT JOIN account_module_access a ON a.user_id=u.id WHERE u.id=?''', (user_id,)).fetchone()
        account = (dict.fromkeys(MODULES, True) if row and row['is_active'] and row['role'] == 'admin'
                   else decode_modules(row['modules']) if row and row['is_active'] else None)
        account = account or dict.fromkeys(MODULES, False)
        stored = {row['project_id']: row['modules'] for row in self.connection.execute(
            'SELECT project_id,modules FROM project_module_access')}
        result = {}
        for project in projects:
            enabled = decode_modules(stored.get(project.id), PROJECT_MODULES)
            if enabled is None:
                enabled = dict.fromkeys(MODULES, False)
            else:
                enabled.update({name: project.metadata.get(flag, default) is True
                                for name, (flag, default) in LEGACY_FLAGS.items()})
            result[project.id] = {name: enabled[name] and account[name] for name in MODULES}
        return result

    def jobs(self, project_ids):
        return JobRepository(self.connection).summaries(project_ids=project_ids, documents_only=True)

    @staticmethod
    def visibility(user_id):
        where, args = 'p.metadata IS NOT NULL', []
        if user_id is not None:
            where += ' AND EXISTS (SELECT 1 FROM translator_project_access a WHERE a.project_id=p.id AND a.user_id=?)'
            args.append(user_id)
        return where, args

    def recipe_names(self, user_id):
        # One authorized read on the dashboard transaction, including projects
        # with many documents. Do not deserialize their full import snapshots.
        where, args = self.visibility(user_id)
        rows = self.connection.execute('''SELECT d.project_id,d.file_key,
            json_extract(b.snapshot,'$.recipe_name') AS recipe_name
            FROM document_baselines b JOIN documents d ON d.id=b.document_id
            JOIN projects p ON p.id=d.project_id WHERE ''' + where, args)
        return {(row['project_id'], row['file_key']): row['recipe_name'] for row in rows}

    def progress(self, user_id):
        """Aggregate saved targets, review stages and tasks on the visible snapshot.

        All project tasks are readable by its authenticated members, independently
        of their assignee. Assignment scopes unread badges, not task visibility.
        No dialogue text, task descriptions or attachment payloads are returned.
        The same entry aggregate feeds translation and review; source files and
        job completion cannot invent or suppress saved translation evidence.
        """
        where, args = self.visibility(user_id)
        rows = self.connection.execute('''WITH visible AS (
            SELECT p.id FROM projects p WHERE ''' + where + '''), entry_counts AS (
            SELECT d.project_id,COUNT(*) AS total,
                SUM(CASE WHEN ''' + TRANSLATED_ENTRY_SQL + ''' THEN 1 ELSE 0 END) AS translated,
                SUM(e.entry_status IN ('edited','approved')) AS reviewed
            FROM visible v JOIN documents d ON d.project_id=v.id
            JOIN translator_editor_entries e ON e.document_id=d.id
            GROUP BY d.project_id)
            SELECT project_id,'translation' AS kind,total,translated AS done FROM entry_counts
            UNION ALL
            SELECT project_id,'review' AS kind,total,reviewed AS done FROM entry_counts
            UNION ALL
            SELECT t.project_id,'tasks' AS kind,COUNT(*) AS total,
                SUM(t.status='resolved') AS done
            FROM visible v JOIN translator_tasks t ON t.project_id=v.id
            GROUP BY t.project_id''', args)
        result = {}
        for row in rows:
            result.setdefault(row['project_id'], {})[row['kind']] = {
                'done': row['done'] or 0, 'total': row['total']}
        return result

    def baselines(self, user_id):
        where, args = self.visibility(user_id)
        where += ''' AND COALESCE(json_extract(b.payload,'$.released'),0)=0
            AND NOT EXISTS (SELECT 1 FROM translation_jobs j WHERE j.document_id=d.id)'''
        relations = '''FROM translation_baselines b JOIN projects p ON p.id=b.project_id
            LEFT JOIN documents d ON d.project_id=b.project_id AND d.file_key=b.file_key'''
        result = {(row['project_id'], row['file_key']): {'baseline': json.loads(row['payload']), 'sources': {}}
                  for row in self.connection.execute(
                      'SELECT b.project_id,b.file_key,b.payload ' + relations + ' WHERE ' + where, args)}
        if result:
            # Only claimed completed units, not all dialogues or target payloads.
            # Blank targets are valid translations; NULL is not confirmed.
            rows = self.connection.execute('''SELECT b.project_id,b.file_key,e.unit_id,e.source_text '''
                + relations + ''' JOIN json_each(b.payload,'$.completed') c
                JOIN translator_editor_entries e ON e.document_id=d.id AND e.unit_id=c.key
                WHERE e.target_text IS NOT NULL AND ''' + where, args)
            for row in rows:
                result[row['project_id'], row['file_key']]['sources'][row['unit_id']] = row['source_text']
        return result

    def starting(self):
        return bool(self.connection.execute("SELECT 1 FROM queue_start_operations WHERE state='pending' LIMIT 1").fetchone())


class DashboardUnitOfWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.dashboard = DashboardRepository(self.connection)
        return self
