"""One transaction for authority, visible feed/count and conditional read state."""

import json
from functools import lru_cache
from urllib.parse import quote, urlencode
from scriptneko.domain.module_access import effective_modules
from .sqlite import UnitOfWork
from .projects import ProjectsRepository

VISIBLE = """n.user_id=? AND n.target_kind != 'chat'
AND sn_notification_module(n.user_id,n.project_id,n.target_kind)
AND EXISTS (SELECT 1 FROM projects p WHERE p.id=n.project_id AND p.metadata IS NOT NULL
    AND (?='admin' OR EXISTS (SELECT 1 FROM translator_project_access a
        WHERE a.user_id=n.user_id AND a.project_id=p.id)))"""
FIELDS = """n.id,n.project_id,n.target_kind,n.context_snapshot,n.from_user_id,n.from_username,n.message,n.is_read,n.created_at,
    p.folder,p.metadata,d.id AS document_id,d.file_key,e.id AS entry_id,e.unit_id,t.id AS task_id"""


class NotificationsRepository:
    def __init__(self, connection):
        self.conn = connection
        # Each repository lives for one read/write unit of work. The bounded
        # cache therefore shares its SQLite authority snapshot, never a grant
        # retained across requests. Filtering happens before COUNT and LIMIT.
        self.modules = lru_cache(maxsize=256)(
            lambda uid, pid: effective_modules(self.conn, uid, pid))
        def visible(uid, pid, kind):
            module = {'entry': 'dialogues', 'task': 'tasks', 'graphic': 'graphics'}.get(kind)
            return module is None or self.modules(uid, pid)[module]
        self.conn.create_function('sn_notification_module', 3, visible)

    def scope_modules(self, user, projects):
        return [(pid, self.modules(user['id'], pid)) for pid in projects]

    def projects(self, user):
        return [
            row["id"]
            for row in self.conn.execute(
                """SELECT p.id FROM projects p
            WHERE p.metadata IS NOT NULL AND (?='admin' OR EXISTS (
                SELECT 1 FROM translator_project_access a WHERE a.user_id=? AND a.project_id=p.id))
            ORDER BY p.id""",
                (user["role"], user["id"]),
            )
        ]

    def summary(self, user):
        return dict(
            self.conn.execute(
                f"""SELECT COALESCE(MAX(n.id),0) through_id,
            COALESCE(SUM(CASE WHEN n.is_read=0 THEN 1 ELSE 0 END),0) unread
            FROM translator_editor_notifications n WHERE {VISIBLE}""",
                (user["id"], user["role"]),
            ).fetchone()
        )

    def latest(self, user, *, through_id, before=None):
        boundary = " AND n.id<=?"
        parameters = [user["id"], user["role"], through_id]
        if before is not None:
            boundary += " AND (n.created_at<? OR (n.created_at=? AND n.id<?))"
            parameters.extend((before["created_at"], before["created_at"], before["id"]))
        rows = [
            dict(row)
            for row in self.conn.execute(
                f"""SELECT {FIELDS}
            FROM translator_editor_notifications n JOIN projects p ON p.id=n.project_id
            LEFT JOIN translator_tasks t ON t.id=n.task_id AND t.project_id=n.project_id
            LEFT JOIN documents d ON d.id=CASE WHEN n.target_kind='task' THEN t.document_id ELSE n.document_id END AND d.project_id=n.project_id
            LEFT JOIN translator_editor_entries e ON e.id=CASE WHEN n.target_kind='task' THEN t.entry_id ELSE n.entry_id END AND e.document_id=d.id
            WHERE {VISIBLE}{boundary}
            ORDER BY n.created_at DESC,n.id DESC LIMIT 11""",
                parameters,
            )
        ]
        has_more = len(rows) > 10
        rows = rows[:10]
        for row in rows:
            folder, metadata = row.pop('folder'), json.loads(row.pop('metadata'))
            snapshot = json.loads(row.pop('context_snapshot') or '{}')
            row['project_label'] = metadata.get('name') or folder
            kind = row['target_kind']
            available = bool(row['task_id']) if kind == 'task' else bool(row['entry_id']) if kind == 'entry' else False
            if kind == 'graphic' and metadata.get('allow_graphics') is True:
                gid, vid, cid = (snapshot.get(key) for key in ('graphic_id','version_id','comment_id'))
                if snapshot.get('project_id') == row['project_id'] and type(gid) is str:
                    asset = self.conn.execute('SELECT 1 FROM project_graphics WHERE project_id=? AND id=? AND purged=0', (row['project_id'],gid)).fetchone()
                    version = vid is None or type(vid) is str and self.conn.execute('SELECT 1 FROM project_graphic_versions WHERE project_id=? AND graphic_id=? AND id=?', (row['project_id'],gid,vid)).fetchone()
                    comment = cid is None or type(cid) is str and self.conn.execute('SELECT 1 FROM project_graphic_comments WHERE project_id=? AND graphic_id=? AND id=?', (row['project_id'],gid,cid)).fetchone()
                    available = bool(asset and version and comment)
            row['target_available'] = available
            row['editor_url'] = None
            if available:
                query = {} if kind == 'graphic' else {'task': row['task_id']} if kind == 'task' else {'file': row['file_key'], 'entry': row['entry_id']}
                query['project_id'] = row['project_id']
                row['editor_url'] = '/editor/' + quote(folder, safe='') + '/?' + urlencode(query)
                if kind == 'graphic':
                    fragment = {'tab':'graphics','graphic':snapshot['graphic_id']}
                    for key in ('version_id','comment_id'):
                        if snapshot.get(key) is not None:
                            fragment[key.removesuffix('_id')] = snapshot[key]
                    row['editor_url'] += '#' + urlencode(fragment)
            else:
                for field in ('document_id', 'file_key', 'entry_id', 'unit_id', 'task_id'):
                    row[field] = None
            if kind == 'task' and not self.modules(user['id'], row['project_id'])['dialogues']:
                for field in ('document_id', 'file_key', 'entry_id', 'unit_id'):
                    row[field] = None
        return rows, has_more

    def get(self, user, identity):
        return self.conn.execute(
            f"""SELECT n.id FROM translator_editor_notifications n
            WHERE {VISIBLE} AND n.id=?""",
            (user["id"], user["role"], identity),
        ).fetchone()

    def mark(self, user, identity):
        self.conn.execute(
            "UPDATE translator_editor_notifications SET is_read=1 WHERE id=? AND user_id=?",
            (identity, user["id"]),
        )

    def mark_through(self, user, boundary):
        self.conn.execute(
            f"""UPDATE translator_editor_notifications SET is_read=1 WHERE id IN (
            SELECT n.id FROM translator_editor_notifications n WHERE {VISIBLE} AND n.id<=? AND n.is_read=0)""",
            (user["id"], user["role"], boundary),
        )


class NotificationsWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        self.notifications = NotificationsRepository(self.connection)
        return self
