"""Bounded SQL projections. Text limits apply before fetching large blobs."""
from scriptneko.services.edits import EditError
from .projects import ProjectsRepository
from .package_people import label_sql
from .sqlite import UnitOfWork

DIALOGUE_SCOPE = ' FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?'


def dialogue_columns(maximum):
    return f'''SELECT e.id,e.document_id,substr(e.unit_id,1,200) AS unit_id,e.revision,e.entry_status,e.last_modified,e.is_locked,d.file_key,
        substr(COALESCE(e.speaker,''),1,200) AS speaker,
        substr(COALESCE(e.source_text,''),1,{maximum}) AS source_text,
        substr(COALESCE(e.target_text,''),1,{maximum}) AS target_text,
        (length(COALESCE(e.source_text,''))>{maximum} OR instr(COALESCE(e.source_text,''),char(0))>0) AS source_truncated,
        (length(COALESCE(e.target_text,''))>{maximum} OR instr(COALESCE(e.target_text,''),char(0))>0) AS target_truncated'''


def clipped(row):
    value = dict(row)
    for key in tuple(value):
        if key.endswith('_truncated') or key == 'is_locked':
            value[key] = bool(value[key])
    return value


class AiAssistantFactsRepository:
    def __init__(self, connection):
        self.conn = connection

    def read(self, pid, item, *, interval=None):
        name = item['name']
        if name == 'list_documents':
            scope, params = ' FROM documents d WHERE d.project_id=?', [pid]
            if item.get('q'):
                scope += ' AND instr(storage_key(d.file_key),?)>0'
                params.append(item['q'].casefold())
            total = self.conn.execute('SELECT COUNT(*)' + scope, params).fetchone()[0]
            rows = [clipped(row) for row in self.conn.execute('''SELECT d.id,
                substr(d.file_key,1,2000) AS file_key,length(d.file_key)>2000 AS file_key_truncated,
                (SELECT COUNT(*) FROM translator_editor_entries e WHERE e.document_id=d.id) AS dialogue_count'''
                + scope + ' ORDER BY d.file_key,d.id LIMIT ?', (*params, item.get('limit', 10)))]
            return dict(kind=name, documents=rows, total=total, truncated=total > len(rows))
        if name == 'search_dialogues':
            scope, params = DIALOGUE_SCOPE, [pid]
            if item.get('q'):
                scope += " AND (instr(storage_key(COALESCE(e.source_text,'')),?)>0 OR instr(storage_key(COALESCE(e.target_text,'')),?)>0 OR instr(storage_key(COALESCE(e.speaker,'')),?)>0 OR instr(storage_key(e.unit_id),?)>0)"
                params.extend([item['q'].casefold()] * 4)
            if 'entry_ids' in item:
                scope += ' AND e.id IN (' + ','.join('?' for _ in item['entry_ids']) + ')'
                params.extend(item['entry_ids'])
            if item.get('status', 'all') != 'all':
                scope += ' AND e.entry_status=?'
                params.append(item['status'])
            total = self.conn.execute('SELECT COUNT(*)' + scope, params).fetchone()[0]
            rows = [clipped(row) for row in self.conn.execute(dialogue_columns(2000) + scope + ' ORDER BY e.id LIMIT ?', (*params, item.get('limit', 10)))]
            return dict(kind=name, dialogues=rows, total=total, truncated=total > len(rows))
        if name == 'dialogue_details':
            row = self.conn.execute(dialogue_columns(16000) + DIALOGUE_SCOPE + ' AND e.id=?', (pid, item['entry_id'])).fetchone()
            if not row:
                raise EditError('not_found', 'Dialogue not found in project')
            row = clipped(row)
            eid = row['id']
            comments = [clipped(r) for r in self.conn.execute(f'''SELECT c.id,substr(c.comment_text,1,1200) AS text,length(c.comment_text)>1200 AS text_truncated,c.created_at,
                substr({label_sql('translator_comments', 'c', 'user_id', 'u.username')},1,100) AS author
                FROM translator_comments c LEFT JOIN translator_users u ON u.id=c.user_id
                WHERE c.kind='editor' AND c.entry_id=? ORDER BY c.id DESC LIMIT 10''', (eid,))]
            history = [clipped(r) for r in self.conn.execute(f'''SELECT h.id,h.revision,h.edited_at,
                substr(h.old_text,1,1200) AS before_text,substr(h.new_text,1,1200) AS after_text,
                length(COALESCE(h.old_text,''))>1200 AS before_text_truncated,length(COALESCE(h.new_text,''))>1200 AS after_text_truncated,
                substr({label_sql('translator_editor_history', 'h', 'user_id', 'u.username')},1,100) AS author
                FROM translator_editor_history h LEFT JOIN translator_users u ON u.id=h.user_id
                WHERE h.entry_id=? ORDER BY h.id DESC LIMIT 5''', (eid,))]
            attachments = [dict(r) for r in self.conn.execute('''SELECT id,size,created_at
                FROM translator_editor_attachments WHERE entry_id=? ORDER BY id LIMIT 10''', (eid,))]
            tasks = [dict(r) for r in self.conn.execute('''SELECT id,substr(title,1,300) AS title,status,progress FROM translator_tasks
                WHERE project_id=? AND entry_id=? ORDER BY updated_at DESC,id DESC LIMIT 10''', (pid, eid))]
            counts = dict(comments=self.conn.execute("SELECT COUNT(*) FROM translator_comments WHERE kind='editor' AND entry_id=?", (eid,)).fetchone()[0],
                history=self.conn.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=?', (eid,)).fetchone()[0],
                attachments=self.conn.execute('SELECT COUNT(*) FROM translator_editor_attachments WHERE entry_id=?', (eid,)).fetchone()[0],
                tasks=self.conn.execute('SELECT COUNT(*) FROM translator_tasks WHERE project_id=? AND entry_id=?', (pid, eid)).fetchone()[0])
            return dict(kind=name, dialogues=[row], comments=comments, history=history, attachments=attachments, tasks=tasks, counts=counts,
                truncated=any(counts[key] > len(value) for key, value in [('comments',comments),('history',history),('attachments',attachments),('tasks',tasks)]))
        if name == 'list_tasks':
            scope, params = ' FROM translator_tasks t WHERE t.project_id=?', [pid]
            if item.get('q'):
                scope += " AND (instr(storage_key(t.title),?)>0 OR instr(storage_key(t.body),?)>0)"
                params.extend([item['q'].casefold()] * 2)
            if item.get('status', 'all') != 'all':
                scope += ' AND t.status=?'
                params.append(item['status'])
            count = self.conn.execute('SELECT COUNT(*)' + scope, params).fetchone()[0]
            rows = [clipped(r) for r in self.conn.execute('''SELECT t.id,substr(t.title,1,300) AS title,substr(COALESCE(t.body,''),1,1000) AS description,length(COALESCE(t.body,''))>1000 AS description_truncated,
                t.status,t.priority,t.progress,t.category,t.kind,t.due_date,t.document_id,t.entry_id,t.updated_at,
                (SELECT COUNT(*) FROM task_activity a WHERE a.task_id=t.id) AS history_count,
                (SELECT COUNT(*) FROM translator_task_comments c WHERE c.task_id=t.id) AS replies_count''' + scope + ' ORDER BY t.updated_at DESC,t.id DESC LIMIT ?', (*params, item.get('limit',10)))]
            for row in rows:
                row['recent_replies'] = [clipped(r) for r in self.conn.execute(f'''SELECT c.id,substr(c.body,1,500) AS text,length(c.body)>500 AS text_truncated,c.created_at,
                    substr({label_sql('translator_task_comments', 'c', 'user_id', 'u.username')},1,100) AS author
                    FROM translator_task_comments c LEFT JOIN translator_users u ON u.id=c.user_id WHERE c.task_id=? ORDER BY c.id DESC LIMIT 2''', (row['id'],))]
                row['replies_truncated'] = row['replies_count'] > len(row['recent_replies'])
            return dict(kind=name, tasks=rows, total=count, truncated=count > len(rows))
        if name == 'task_details':
            return self.task_details(pid, item['task_id'], item.get('replies_offset', 0))
        if name == 'recent_activity':
            return self.activity(pid, item.get('limit', 10), interval)
        raise EditError('invalid', 'Unknown bounded project fact tool')

    def task_details(self, pid, tid, offset):
        row = self.conn.execute(f'''SELECT t.id,substr(t.title,1,300) AS title,substr(t.body,1,8000) AS description,length(t.body)>8000 AS description_truncated,
            t.status,t.priority,t.progress,t.category,t.kind,t.due_date,t.document_id,t.entry_id,t.revision,t.created_at,t.updated_at,
            substr({label_sql('translator_tasks', 't', 'created_by', 'u.username')},1,100) AS author
            FROM translator_tasks t LEFT JOIN translator_users u ON u.id=t.created_by WHERE t.project_id=? AND t.id=?''', (pid, tid)).fetchone()
        if not row:
            raise EditError('not_found', 'Task not found in project')
        replies = [clipped(r) for r in self.conn.execute(f'''SELECT c.id,substr(c.body,1,1500) AS text,length(c.body)>1500 AS text_truncated,c.created_at,
            substr({label_sql('translator_task_comments', 'c', 'user_id', 'u.username')},1,100) AS author
            FROM translator_task_comments c LEFT JOIN translator_users u ON u.id=c.user_id WHERE c.task_id=? ORDER BY c.id LIMIT 10 OFFSET ?''', (tid, offset))]
        history = [dict(r) for r in self.conn.execute(f'''SELECT h.id,h.action,h.revision,h.created_at,
            substr({label_sql('task_activity', 'h', 'user_id', 'h.username')},1,100) AS author
            FROM task_activity h WHERE h.task_id=? ORDER BY h.id DESC LIMIT 10''', (tid,))]
        # No BLOB, digest, storage filename or URLs enter the model context.
        attachments = [dict(r) for r in self.conn.execute('''SELECT id,comment_id,substr(filename,1,255) AS filename,size,media_type,created_at
            FROM task_attachments WHERE task_id=? ORDER BY id LIMIT 20''', (tid,))]
        counts = dict(replies=self.conn.execute('SELECT COUNT(*) FROM translator_task_comments WHERE task_id=?', (tid,)).fetchone()[0],
            history=self.conn.execute('SELECT COUNT(*) FROM task_activity WHERE task_id=?', (tid,)).fetchone()[0],
            attachments=self.conn.execute('SELECT COUNT(*) FROM task_attachments WHERE task_id=?', (tid,)).fetchone()[0])
        return dict(kind='task_details', task=clipped(row), replies=replies, history=history, attachments=attachments, counts=counts,
            replies_offset=offset, replies_limit=10, next_replies_offset=offset+10 if counts['replies']>offset+10 else None,
            truncated=counts['replies']>offset+len(replies) or counts['history']>len(history) or counts['attachments']>len(attachments))

    def activity(self, pid, limit, interval):
        constraints = ' AND h.edited_at>=? AND h.edited_at<?' if interval else ''
        arguments = [pid, interval['start'], interval['end']] if interval else [pid]
        dialogues = [dict(row) for row in self.conn.execute('''SELECT h.id,h.entry_id,h.revision,h.edited_at AS created_at,d.id AS document_id,d.file_key,
            substr(e.unit_id,1,200) AS unit_id FROM translator_editor_history h JOIN translator_editor_entries e ON e.id=h.entry_id
            JOIN documents d ON d.id=e.document_id WHERE d.project_id=?''' + constraints + ' ORDER BY h.edited_at DESC,h.id DESC LIMIT ?', (*arguments, limit))]
        constraints = ' AND h.created_at>=? AND h.created_at<?' if interval else ''
        tasks = [dict(row) for row in self.conn.execute('''SELECT h.id,h.task_id,h.action,h.revision,h.created_at,substr(t.title,1,300) AS title
            FROM task_activity h JOIN translator_tasks t ON t.id=h.task_id WHERE t.project_id=?''' + constraints + ' ORDER BY h.created_at DESC,h.id DESC LIMIT ?', (*arguments, limit))]
        return dict(kind='recent_activity', timezone='UTC', period=interval, dialogue_events=dialogues, task_events=tasks,
            per_kind_limit=limit, is_bounded_sample=True)


class AiAssistantFactsWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        self.facts = AiAssistantFactsRepository(self.connection)
        return self
