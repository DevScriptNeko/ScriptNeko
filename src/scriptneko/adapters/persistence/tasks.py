"""Task persistence, all writes belong to the caller's transaction."""

import json
from hashlib import sha256
from .sqlite import UnitOfWork
from .edits import EditsRepository
from .package_people import label_sql, identity_sql, clear_attribution, EFFECTIVE_HISTORICAL_VOTES

FIELDS = "id,project_id,title,body,status,category,assigned_to,assign_everyone,created_by,created_at,updated_at,revision,priority,due_date,labels,progress,checklist,kind"
JOINS = """ FROM translator_tasks t JOIN projects p ON p.id=t.project_id
    LEFT JOIN documents d ON d.id=t.document_id AND d.project_id=t.project_id
    LEFT JOIN translator_editor_entries e ON e.id=t.entry_id AND e.document_id=d.id"""
CONTEXT = "d.id AS document_id,e.id AS entry_id,d.file_key,e.unit_id"
def ai_origin(alias):
    return f"""(SELECT json_object('run_id',a.run_id,'proposal_id',a.proposal_id,
        'role',a.role,'provider',a.provider,'model',a.model)
        FROM (SELECT * FROM ai_team_task_origins UNION ALL SELECT * FROM ai_team_graphic_task_origins) a
        WHERE a.task_id={alias}.id) AS ai_origin"""

SELECT = "SELECT " + ",".join("t." + field for field in FIELDS.split(",")) + "," + CONTEXT + f""",
    {label_sql('translator_tasks', 't', 'assigned_to', 'au.username')} AS assignee_username,
    {label_sql('translator_tasks', 't', 'created_by', 'cu.username')} AS creator_username,
    (SELECT COUNT(*) FROM translator_task_comments tc WHERE tc.task_id=t.id) AS comment_count,
    {ai_origin('t')}
    """ + JOINS + """
    LEFT JOIN translator_users au ON au.id=t.assigned_to
    LEFT JOIN translator_users cu ON cu.id=t.created_by WHERE p.id=? AND p.metadata IS NOT NULL"""


class TasksRepository:
    def __init__(self, connection):
        self.conn = connection
        self.edits = EditsRepository(connection)

    def authorize(self, actor, project_id):
        # Capability links grant the dialogue workspace, not task administration.
        from scriptneko.domain.module_access import effective_modules
        return self.edits.authorize(actor, project_id, "tasks") | {
            'modules': effective_modules(self.conn, actor.user_id, project_id)}

    def folder(self, project_id):
        return self.conn.execute(
            "SELECT folder FROM projects WHERE id=?", (project_id,)
        ).fetchone()["folder"]

    def entry(self, identity):
        return self.edits.entry(identity)

    def document(self, project_id, document_id):
        return self.conn.execute(
            "SELECT id,file_key FROM documents WHERE project_id=? AND id=?",
            (project_id, document_id),
        ).fetchone()

    def can_assign(self, project_id, user_id):
        return bool(
            self.conn.execute(
                """SELECT 1 FROM translator_users u WHERE u.id=? AND u.is_active=1
            AND (u.role='admin' OR EXISTS (SELECT 1 FROM translator_project_access a WHERE a.user_id=u.id AND a.project_id=?))""",
                (user_id, project_id),
            ).fetchone()
        )

    @staticmethod
    def scope():
        return JOINS + """
            LEFT JOIN task_reads r ON r.task_id=t.id AND r.actor_key=?
            WHERE p.id=? AND p.metadata IS NOT NULL"""

    def counts(self, project_id, actor):
        return dict(
            self.conn.execute(
                """SELECT COUNT(*) AS total,
            COALESCE(SUM(t.status!='resolved'),0) AS open_count,
            COALESCE(SUM(CASE WHEN r.task_id IS NULL AND
                (t.assign_everyone=1 OR t.assigned_to=?) THEN 1 ELSE 0 END),0) AS relevant_unread,
            COALESCE(SUM(t.status='todo'),0) AS todo_count,
            COALESCE(SUM(t.status='in_progress'),0) AS in_progress_count,
            COALESCE(SUM(t.status='resolved'),0) AS resolved_count,
            CAST(COALESCE(ROUND(AVG(t.progress)),0) AS INTEGER) AS average_progress"""
                + self.scope(),
                (actor.user_id, actor.key, project_id),
            ).fetchone()
        )

    @staticmethod
    def decode(row):
        row = dict(row)
        for key in ("labels", "checklist"):
            row[key] = json.loads(row[key])
        if row.get('ai_origin'):
            row['ai_origin'] = json.loads(row['ai_origin'])
        return row

    @staticmethod
    def order(sort, prefix):
        p = prefix + "."
        tie = p + "id DESC"
        choices = {
            "default": f"({p}status='resolved'),{p}created_at DESC,{tie}",
            "newest": f"{p}created_at DESC,{tie}",
            "oldest": f"{p}created_at ASC,{p}id ASC",
            "updated": f"{p}updated_at DESC,{tie}",
            "priority": f"CASE {p}priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,{p}created_at DESC,{tie}",
            "due": f"({p}due_date IS NULL),{p}due_date ASC,{tie}",
            "title": f"storage_key({p}title),{tie}",
        }
        return choices[sort]

    def page(self, project_id, actor, *, limit, offset, status, category, q,
             priority="all", assignee="all", label="", due="all", sort="default", entry_id=None):
        scope, params = self.scope(), [actor.key, project_id]
        counts = self.counts(project_id, actor)
        if entry_id is not None:
            scope += " AND e.id=?"
            params.append(entry_id)
        if status == "unread":
            scope += " AND r.task_id IS NULL"
        elif status != "all":
            scope += " AND t.status=?"
            params.append(status)
        if category != "all":
            scope += " AND COALESCE(NULLIF(t.category,''),'other')=?"
            params.append(category)
        if q:
            scope += " AND (instr(storage_key(COALESCE(t.title,'')),?)>0 OR instr(storage_key(COALESCE(t.body,'')),?)>0)"
            params.extend([q.casefold(), q.casefold()])
        if priority != "all":
            scope += " AND t.priority=?"
            params.append(priority)
        if assignee in {"me", "unassigned", "everyone"}:
            if assignee == "me":
                scope += " AND t.assigned_to=?"
                params.append(actor.user_id)
            elif assignee == "unassigned":
                scope += """ AND t.assigned_to IS NULL AND t.assign_everyone=0 AND NOT EXISTS
                    (SELECT 1 FROM package_attributions a WHERE a.table_name='translator_tasks'
                     AND a.row_id=CAST(t.id AS TEXT) AND a.field_name='assigned_to')"""
            else:
                scope += " AND t.assign_everyone=1"
        elif assignee != "all":
            scope += " AND t.assigned_to=?"
            params.append(int(assignee))
        if label:
            scope += " AND EXISTS(SELECT 1 FROM json_each(t.labels) WHERE storage_key(value)=?)"
            params.append(label.casefold())
        if due == "overdue":
            scope += " AND t.due_date<date('now') AND t.status!='resolved'"
        elif due == "scheduled":
            scope += " AND t.due_date IS NOT NULL"
        elif due == "unscheduled":
            scope += " AND t.due_date IS NULL"
        total = self.conn.execute("SELECT COUNT(*)" + scope, params).fetchone()[0]
        offset = min(offset, max(0, (total - 1) // limit * limit))
        # Do not fetch task descriptions or aggregate replies outside the selected page.
        fields = [field for field in FIELDS.split(",") if field != "body"]
        query = (
            "WITH selected AS (SELECT "
            + ",".join("t." + field for field in fields)
            + "," + CONTEXT + ",(r.task_id IS NOT NULL) AS is_seen"
            + scope
            + " ORDER BY " + self.order(sort, "t") + " LIMIT ? OFFSET ?) "
            + f"""SELECT s.*,{label_sql('translator_tasks', 's', 'assigned_to', 'au.username')} AS assignee_username,
                     {label_sql('translator_tasks', 's', 'created_by', 'cu.username')} AS creator_username,
                     (SELECT COUNT(*) FROM translator_task_comments tc WHERE tc.task_id=s.id) AS comment_count,
                     {ai_origin('s')}
                     FROM selected s LEFT JOIN translator_users au ON au.id=s.assigned_to
                     LEFT JOIN translator_users cu ON cu.id=s.created_by
                     ORDER BY """ + self.order(sort, "s")
        )
        rows = [self.decode(row) for row in self.conn.execute(query, (*params, limit, offset))]
        for row in rows:
            row["is_seen"] = bool(row["is_seen"])
        return dict(tasks=rows, total=total, counts=counts, limit=limit, offset=offset)

    def mark_read(self, project_id, actor, identities):
        self.conn.executemany(
            """INSERT OR IGNORE INTO task_reads(actor_key,task_id)
            SELECT ?,t.id FROM translator_tasks t JOIN projects p ON p.id=t.project_id
            WHERE p.id=? AND p.metadata IS NOT NULL AND t.id=?""",
            [(actor.key, project_id, identity) for identity in identities],
        )

    def get(self, project_id, task_id):
        row = self.conn.execute(
            SELECT + " AND t.id=?", (project_id, task_id)
        ).fetchone()
        return self.decode(row) if row else None

    def poll(self, task_id, user_id):
        row = self.conn.execute('SELECT closed FROM task_polls WHERE task_id=?', (task_id,)).fetchone()
        if row is None:
            return None
        options = [dict(option) for option in self.conn.execute('''WITH votes AS (
            SELECT task_id,option_id FROM task_poll_votes UNION ALL SELECT task_id,option_id FROM ('''
            + EFFECTIVE_HISTORICAL_VOTES + ''')) SELECT o.id,o.text,COUNT(v.option_id) AS votes
            FROM task_poll_options o LEFT JOIN votes v ON v.task_id=o.task_id AND v.option_id=o.id
            WHERE o.task_id=? GROUP BY o.id ORDER BY o.position''', (task_id,))]
        own = self.conn.execute('''SELECT option_id FROM task_poll_votes WHERE task_id=? AND user_id=?
            UNION ALL SELECT option_id FROM (''' + EFFECTIVE_HISTORICAL_VOTES + ''')
            WHERE task_id=? AND mapped_user_id=? LIMIT 1''', (task_id, user_id, task_id, user_id)).fetchone()
        return dict(closed=bool(row['closed']), total_votes=sum(option['votes'] for option in options),
                    my_option_id=own['option_id'] if own else None, options=options)

    def poll_option(self, task_id, option_id):
        return bool(self.conn.execute('SELECT 1 FROM task_poll_options WHERE task_id=? AND id=?', (task_id, option_id)).fetchone())

    def vote(self, task_id, user_id, option_id):
        # An explicit account mapping makes the historical vote that account's
        # current vote. Changing or withdrawing it replaces that imported vote.
        self.conn.execute('''DELETE FROM package_poll_votes WHERE task_id=? AND person_id IN
            (SELECT id FROM package_people WHERE mapped_user_id=?)''', (task_id, user_id))
        if option_id is None:
            self.conn.execute('DELETE FROM task_poll_votes WHERE task_id=? AND user_id=?', (task_id, user_id))
        else:
            self.conn.execute('''INSERT INTO task_poll_votes(task_id,user_id,option_id) VALUES (?,?,?)
                ON CONFLICT(task_id,user_id) DO UPDATE SET option_id=excluded.option_id,updated_at=CURRENT_TIMESTAMP''',
                              (task_id, user_id, option_id))

    def close_poll(self, task_id, closed):
        self.conn.execute('UPDATE task_polls SET closed=? WHERE task_id=?', (closed, task_id))
        self.conn.execute('UPDATE translator_tasks SET revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?', (task_id,))

    def has_comment(self, task_id, comment_id):
        return (
            self.conn.execute(
                "SELECT 1 FROM translator_task_comments WHERE task_id=? AND id=?",
                (task_id, comment_id),
            ).fetchone()
            is not None
        )

    def comment_author(self, task_id, comment_id):
        row = self.conn.execute('SELECT user_id FROM translator_task_comments WHERE task_id=? AND id=?',
                                (task_id, comment_id)).fetchone()
        return row['user_id'] if row else None

    def comments(self, task_id, *, limit, offset, around):
        total = self.conn.execute(
            "SELECT COUNT(*) FROM translator_task_comments WHERE task_id=?", (task_id,)
        ).fetchone()[0]
        last = max(0, (total - 1) // limit * limit)
        if around is not None:
            rank = self.conn.execute(
                "SELECT COUNT(*) FROM translator_task_comments WHERE task_id=? AND id<?",
                (task_id, around),
            ).fetchone()[0]
            offset = rank // limit * limit
        else:
            offset = last if offset == "last" else min(offset, last)
        rows = [
            dict(row)
            for row in self.conn.execute(
                f"""SELECT tc.*,{label_sql('translator_task_comments', 'tc', 'user_id', 'u.username')} AS username FROM translator_task_comments tc
            LEFT JOIN translator_users u ON u.id=tc.user_id WHERE tc.task_id=? ORDER BY tc.id LIMIT ? OFFSET ?""",
                (task_id, limit, offset),
            )
        ]
        return {"comments": rows, "total": total, "limit": limit, "offset": offset}

    def create(self, project_id, actor, values):
        fields = (
            "title",
            "body",
            "category",
            "assigned_to",
            "assign_everyone",
            "document_id",
            "entry_id",
            "priority", "due_date", "labels", "progress", "checklist",
        )
        document = self.document(project_id, values['document_id']) if values['document_id'] else None
        entry = self.entry(values['entry_id']) if values['entry_id'] is not None else None
        snapshot = dict(version=1, project_id=project_id, folder=self.folder(project_id),
                        document_id=values['document_id'], entry_id=values['entry_id'],
                        file_key=document['file_key'] if document else None,
                        unit_id=entry['unit_id'] if entry else None)
        values = dict(priority="normal", due_date=None, labels=[], progress=0, checklist=[]) | values
        stored = dict(values, labels=json.dumps(values["labels"], ensure_ascii=False),
                      checklist=json.dumps(values["checklist"], ensure_ascii=False))
        identity = self.conn.execute(
            """INSERT INTO translator_tasks
            (project_id,created_by,title,body,category,assigned_to,assign_everyone,document_id,entry_id,
             priority,due_date,labels,progress,checklist,context_snapshot,kind)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (project_id, actor, *(stored[key] for key in fields), json.dumps(snapshot), values.get('kind', 'task')),
        ).lastrowid
        if values.get('kind') == 'poll':
            self.conn.execute('INSERT INTO task_polls(task_id) VALUES (?)', (identity,))
            self.conn.executemany('INSERT INTO task_poll_options(task_id,position,text) VALUES (?,?,?)',
                                  [(identity, position, value) for position, value in enumerate(values['poll_options'])])
        return identity

    def reply(self, task_id, actor, text):
        identity = self.conn.execute(
            "INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,?,?)",
            (task_id, actor, text),
        ).lastrowid
        self.conn.execute(
            "UPDATE translator_tasks SET updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (task_id,),
        )
        return identity

    def update(self, identity, values):
        # Column names come only from the service allowlist.
        assert values and not set(values) - {"status", "category", "title", "body", "assigned_to", "assign_everyone", "priority", "due_date", "labels", "progress", "checklist"}
        if 'assigned_to' in values or values.get('assign_everyone'):
            clear_attribution(self.conn, 'translator_tasks', identity, 'assigned_to')
        values = {key: json.dumps(value, ensure_ascii=False) if key in {"labels", "checklist"} else value
                  for key, value in values.items()}
        columns = ",".join(key + "=?" for key in values)
        self.conn.execute(
            f"UPDATE translator_tasks SET {columns},revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (*values.values(), identity),
        )

    def delete(self, identity):
        self.conn.execute("DELETE FROM translator_tasks WHERE id=?", (identity,))

    def uploads_allowed(self, project_id):
        row = self.conn.execute('SELECT metadata FROM projects WHERE id=?', (project_id,)).fetchone()
        return bool(json.loads(row['metadata']).get('allow_user_uploads', True))

    def attachments(self, task_id):
        return [dict(row) for row in self.conn.execute(f'''SELECT a.id,a.task_id,a.comment_id,a.user_id,a.filename,a.size,a.sha256,a.media_type,a.created_at,{label_sql('task_attachments', 'a', 'user_id', 'u.username')} AS username
            FROM task_attachments a LEFT JOIN translator_users u ON u.id=a.user_id WHERE task_id=? ORDER BY a.id''', (task_id,))]

    def graphic_links(self, project_id, task_id, user_id, *, limit=None):
        if type(user_id) is not int or not self.conn.execute('''SELECT 1 FROM translator_users u
            WHERE u.id=? AND u.is_active=1 AND (u.role='admin' OR EXISTS(
                SELECT 1 FROM translator_project_access a WHERE a.project_id=? AND a.user_id=u.id))''',(user_id,project_id)).fetchone():
            return []
        row = self.conn.execute('SELECT metadata FROM projects WHERE id=? AND metadata IS NOT NULL', (project_id,)).fetchone()
        if not row or json.loads(row['metadata']).get('allow_graphics') is not True:
            return []
        from scriptneko.domain.module_access import module_allowed
        if not module_allowed(self.conn, user_id, project_id, 'graphics'):
            return []
        # Task media points at the immutable graphics version; bytes remain owned
        # by the graphics module and its independently authorized image routes.
        query = '''SELECT l.graphic_id,g.name,l.version_id,l.comment_id,g.archived,
            v.id AS media_version_id,v.project_id,v.filename,v.mime,v.size,v.sha256,v.width,v.height,v.locale,v.kind,
            (v.kind='localized' AND v.source_version_id IS NOT g.current_source_version_id) AS stale
            FROM task_graphic_links l JOIN project_graphics g ON g.id=l.graphic_id AND g.project_id=l.project_id
            JOIN translator_tasks t ON t.id=l.task_id AND t.project_id=l.project_id
            JOIN project_graphic_versions v ON v.project_id=g.project_id AND v.graphic_id=g.id
                AND v.id=COALESCE(l.version_id,g.current_source_version_id)
            WHERE l.project_id=? AND l.task_id=? AND g.purged=0 AND v.blob_id IS NOT NULL
            ORDER BY l.created_at,l.id'''
        rows = self.conn.execute(query + (' LIMIT ?' if limit is not None else ''),
                                 (project_id,task_id,limit) if limit is not None else (project_id,task_id))
        links = []
        for item in rows:
            value = dict(item)
            media = {key: value[key] for key in ('project_id','filename','mime','size','sha256','width','height','locale','kind')}
            media.update(version_id=value['media_version_id'],stale=bool(value['stale']))
            links.append({key: value[key] for key in ('graphic_id','name','version_id','comment_id')}
                         | dict(archived=bool(value['archived']),media=media))
        return links

    def attachment(self, task_id, identity, *, content=False):
        fields = 'a.*' if content else 'a.id,a.task_id,a.comment_id,a.user_id,a.filename,a.size,a.sha256,a.media_type,a.created_at'
        row = self.conn.execute(f'''SELECT {fields},{label_sql('task_attachments', 'a', 'user_id', 'u.username')} AS username FROM task_attachments a
            LEFT JOIN translator_users u ON u.id=a.user_id WHERE a.task_id=? AND a.id=?''', (task_id, identity)).fetchone()
        return dict(row) if row else None

    def root_attachments(self, task_id, *, limit):
        return [dict(row) for row in self.conn.execute('''SELECT id,filename,size,sha256
            FROM task_attachments WHERE task_id=? AND comment_id IS NULL ORDER BY id LIMIT ?''', (task_id, limit))]

    def root_attachment_stream(self, task_id, identity):
        # The caller owns the read snapshot and closes this incremental BLOB.
        if not self.conn.execute('''SELECT 1 FROM task_attachments
                WHERE task_id=? AND id=? AND comment_id IS NULL''', (task_id, identity)).fetchone():
            raise LookupError('Root attachment not found in task')
        return self.conn.blobopen('task_attachments', 'content', identity, readonly=True)

    def graphic_attachment_stream(self, project_id, task_id, graphic_id, version_id):
        # graphic_links authorized this caller in the same read snapshot. Recheck
        # the scoped link/version relation before opening the existing bytes.
        row = self.conn.execute('''SELECT b.rowid FROM task_graphic_links l
            JOIN project_graphics g ON g.project_id=l.project_id AND g.id=l.graphic_id
            JOIN project_graphic_versions v ON v.project_id=g.project_id AND v.graphic_id=g.id
                AND v.id=COALESCE(l.version_id,g.current_source_version_id)
            JOIN project_graphic_blobs b ON b.project_id=v.project_id AND b.id=v.blob_id
                AND b.sha256=v.sha256 AND b.size=v.size AND b.mime=v.mime
            WHERE l.project_id=? AND l.task_id=? AND g.id=? AND v.id=? AND g.purged=0''',
            (project_id,task_id,graphic_id,version_id)).fetchone()
        if row is None:
            raise LookupError('Linked graphic version is no longer available')
        return self.conn.blobopen('project_graphic_blobs', 'content', row[0], readonly=True)

    def add_attachment(self, task_id, actor, filename, data, digest, *, comment_id=None, media_type=None):
        identity = self.conn.execute('''INSERT INTO task_attachments(task_id,comment_id,user_id,filename,size,sha256,content,media_type)
            VALUES (?,?,?,?,?,?,?,?)''', (task_id, comment_id, actor, filename, len(data), digest, data, media_type)).lastrowid
        self.conn.execute('UPDATE translator_tasks SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (task_id,))
        return identity

    def remove_attachment(self, task_id, identity):
        self.conn.execute('DELETE FROM task_attachments WHERE task_id=? AND id=?', (task_id, identity))
        self.conn.execute('UPDATE translator_tasks SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (task_id,))

    def attachment_usage(self, task_id):
        return self.conn.execute('SELECT COUNT(*),COALESCE(SUM(size),0) FROM task_attachments WHERE task_id=?', (task_id,)).fetchone()

    def reaction_users(self, task_id, comment_id, reaction, *, limit=50, offset=0):
        where = 'r.task_id=? AND r.comment_id IS ? AND r.reaction=?'
        total = self.conn.execute('SELECT COUNT(*) FROM task_post_reactions r WHERE ' + where,
                                  (task_id, comment_id, reaction)).fetchone()[0]
        label = label_sql('task_post_reactions', 'r', 'user_id', 'COALESCE(u.username,r.username)')
        rows = [dict(row) for row in self.conn.execute(f'''SELECT r.user_id,{label} AS username
            FROM task_post_reactions r LEFT JOIN translator_users u ON u.id=r.user_id
            WHERE {where} ORDER BY r.id LIMIT ? OFFSET ?''', (task_id, comment_id, reaction, limit, offset))]
        return dict(users=rows, total=total, offset=offset, limit=limit)

    def reactions(self, task_id, comment_id, user_id):
        # Names are bounded even when a popular post has thousands of reactors.
        # Historical persons remain distinct rows, including many-to-one account mappings.
        mapped = '''EXISTS(SELECT 1 FROM package_attributions a JOIN package_people p ON p.id=a.person_id
            WHERE a.table_name='task_post_reactions' AND a.row_id=CAST(r.id AS TEXT)
            AND a.field_name='user_id' AND p.mapped_user_id=?)'''
        result = []
        for row in self.conn.execute(f'''SELECT reaction,COUNT(*) AS count,MAX(r.user_id=? OR {mapped}) AS mine
            FROM task_post_reactions r WHERE task_id=? AND comment_id IS ? GROUP BY reaction ORDER BY MIN(id)''',
                                     (user_id, user_id, task_id, comment_id)):
            names = self.reaction_users(task_id, comment_id, row['reaction'])
            result.append(dict(reaction=row['reaction'], count=row['count'], mine=bool(row['mine']),
                               users=names['users'], users_truncated=names['total'] > len(names['users'])))
        return result

    def react(self, task_id, comment_id, user_id, reaction):
        # An explicit change replaces this account's native reaction and every
        # imported person deliberately mapped to it. Read/import never merges evidence.
        self.conn.execute('''DELETE FROM task_post_reactions WHERE task_id=? AND comment_id IS ? AND
            (user_id=? OR id IN (SELECT CAST(a.row_id AS INTEGER) FROM package_attributions a
                JOIN package_people p ON p.id=a.person_id WHERE a.table_name='task_post_reactions'
                AND a.field_name='user_id' AND p.mapped_user_id=?))''', (task_id, comment_id, user_id, user_id))
        if reaction is not None:
            self.conn.execute('''INSERT INTO task_post_reactions(task_id,comment_id,user_id,username,reaction)
                SELECT ?,?,id,username,? FROM translator_users WHERE id=?''', (task_id, comment_id, reaction, user_id))

    @staticmethod
    def activity_changes(before, values):
        result = {}
        for key, value in values.items():
            old = before[key]
            if old == value:
                continue
            if key == "body":
                # Activity is an audit of metadata changes, not a second description store.
                def description(text):
                    return dict(preview=text[:240], length=len(text), sha256=sha256(text.encode()).hexdigest())
                old, value = description(old or ""), description(value)
            result[key] = dict(before=old, after=value)
        return result

    def record_activity(self, task_id, actor, action, revision, changes):
        self.conn.execute('''INSERT INTO task_activity(task_id,user_id,username,action,revision,changes)
            VALUES (?,?,(SELECT username FROM translator_users WHERE id=?),?,?,?)''',
                          (task_id, actor, actor, action, revision, json.dumps(changes, ensure_ascii=False)))

    def activity(self, task_id, *, limit, offset, around, q="", user_id=None, since=None, until=None):
        username = label_sql('task_activity', 'task_activity', 'user_id', 'username')
        conditions, parameters = ['task_id=?'], [task_id]
        if q:
            # instr is literal: %, _, quotes and backslashes never become query syntax.
            conditions.append(f'''(instr(storage_key(COALESCE({username},'')),?)>0 OR EXISTS
                (SELECT 1 FROM json_tree(task_activity.changes) value
                 WHERE value.type NOT IN ('object','array','null')
                 AND instr(storage_key(CAST(value.value AS TEXT)),?)>0))''')
            parameters.extend((q.casefold(), q.casefold()))
        if user_id == "anonymous":
            conditions.append('user_id IS NULL')
        elif user_id is not None:
            conditions.append('user_id=?')
            parameters.append(user_id)
        if since is not None:
            conditions.append('created_at>=?')
            parameters.append(since)
        if until is not None:
            conditions.append('created_at<?')
            parameters.append(until)
        where = ' AND '.join(conditions)
        total = self.conn.execute('SELECT COUNT(*) FROM task_activity WHERE ' + where, parameters).fetchone()[0]
        last = max(0, (total - 1) // limit * limit)
        offset = last if offset == "last" else min(offset, last)
        rows = []
        for row in self.conn.execute(f'''SELECT id,task_id,user_id,{username} AS username,action,revision,changes,created_at
            FROM task_activity WHERE ''' + where + ' ORDER BY id LIMIT ? OFFSET ?', (*parameters, limit, offset)):
            item = dict(row)
            item["changes"] = json.loads(item["changes"])
            rows.append(item)
        # Authors come from the complete authorized task, independent of page/filters.
        # A renamed account has one option with its latest recorded name. NULL includes
        # guests and accounts removed through the existing ON DELETE SET NULL policy.
        authors = [dict(row) for row in self.conn.execute(f'''SELECT user_id,{username} AS username
            FROM task_activity WHERE id IN (SELECT MAX(id) FROM task_activity
            WHERE task_id=? GROUP BY {identity_sql('task_activity', 'task_activity', 'user_id', 'user_id')})
            ORDER BY user_id IS NULL,username COLLATE NOCASE,user_id''', (task_id,))]
        return dict(activity=rows, total=total, limit=limit, offset=offset, authors=authors)

    def recipients(self, project_id):
        return [dict(row) for row in self.conn.execute(
            """SELECT u.id,u.username FROM translator_users u
            WHERE u.is_active=1 AND (u.role='admin' OR EXISTS (
                SELECT 1 FROM translator_project_access a
                WHERE a.user_id=u.id AND a.project_id=?))""", (project_id,))]

    def notify(self, recipient, task, sender):
        self._notify(recipient, task, sender, "Assigned you a task: " + task["title"][:200])

    def notify_mention(self, recipient, task, sender, text):
        # Store a plain-text excerpt, as dialogue mentions do; no user-authored
        # HTML or mention account identities enter the notification payload.
        self._notify(recipient, task, sender, task['title'][:200] + ' — ' + text[:300])

    def _notify(self, recipient, task, sender, message):
        snapshot = dict(version=1, project_id=task['project_id'], folder=self.folder(task['project_id']),
                        document_id=task['document_id'], entry_id=task['entry_id'],
                        file_key=task['file_key'], unit_id=task['unit_id'], task_id=task['id'])
        self.conn.execute(
            """INSERT INTO translator_editor_notifications
            (user_id,project_id,target_kind,context_snapshot,from_user_id,from_username,message,task_id)
            SELECT ?,?,'task',?,id,username,?,? FROM translator_users WHERE id=?""",
            (
                recipient,
                task["project_id"],
                json.dumps(snapshot),
                message,
                task["id"],
                sender,
            ),
        )

    def receipt(self, actor, operation):
        row = self.conn.execute(
            "SELECT fingerprint,result FROM task_operations WHERE actor_key=? AND operation_id=?",
            (actor, operation),
        ).fetchone()
        return (
            {"fingerprint": row["fingerprint"], "result": json.loads(row["result"])}
            if row
            else None
        )

    def record(self, actor, operation, fingerprint, result):
        self.conn.execute(
            "INSERT INTO task_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)",
            (actor, operation, fingerprint, json.dumps(result)),
        )


class TasksWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.tasks = TasksRepository(self.connection)
        return self
