# SPDX-License-Identifier: GPL-3.0-only
"""Scoped project graphics projections and caller-owned SQLite writes."""
import json
from contextlib import contextmanager
from threading import get_ident
from time import time
from uuid import uuid4, uuid7

from scriptneko.domain.project_graphics import MAX_GLOBAL_BYTES, MAX_LOCALIZATIONS, MAX_VERSIONS
from scriptneko.services.edits import Actor, EditError
from scriptneko.domain.module_access import module_allowed
from .edits import EditsRepository, effective_roles
from .projects import ProjectsRepository
from .tasks import TasksRepository
from .sqlite import UnitOfWork, connect
from .package_people import label_sql, clear_attribution
from .graphic_capacity import GraphicCapacity


class ProjectGraphicsRepository:
    def __init__(self, connection, *, work=None, project_byte_limit=None):
        self.conn = connection
        self.new_id = uuid4
        self.capacity = GraphicCapacity(connection, work, project_byte_limit)

    def require_capacity(self, project_id, files, size):
        self.capacity.require_project(project_id, files, size)

    def invalidate_capacity(self):
        self.capacity.invalidate()

    def authorize(self, actor, project_id, action='read'):
        if not isinstance(actor, Actor) or type(actor.user_id) is not int or not 0 < actor.user_id < (1 << 53):
            raise EditError('forbidden', 'An active signed-in project account is required')
        user = self.conn.execute('SELECT role,is_active FROM translator_users WHERE id=?', (actor.user_id,)).fetchone()
        if not user or not user['is_active']:
            raise EditError('forbidden', 'An active signed-in project account is required')
        row = self.conn.execute('SELECT metadata FROM projects WHERE id=? AND metadata IS NOT NULL', (project_id,)).fetchone()
        if not row:
            raise EditError('not_found', 'Project not found')
        admin = user['role'] == 'admin'
        if not admin and not self.conn.execute('SELECT 1 FROM translator_project_access WHERE project_id=? AND user_id=?', (project_id, actor.user_id)).fetchone():
            raise EditError('forbidden', 'Project access denied')
        if json.loads(row['metadata']).get('allow_graphics') is not True:
            raise EditError('disabled', 'Project graphics module is disabled')
        from scriptneko.domain.module_access import require_module
        require_module(self.conn, actor.user_id, project_id, 'graphics', metadata=json.loads(row['metadata']))
        roles = set(effective_roles(self.conn, actor.user_id, project_id))
        capabilities = dict(can_edit=bool(admin or 'graphics_editor' in roles),
            can_review=bool(admin or 'graphics_reviewer' in roles), can_comment=True, can_purge=admin)
        if action not in ('read', 'comment', 'edit', 'review', 'purge'):
            raise EditError('invalid', 'Unknown graphics permission')
        if action in ('edit', 'review', 'purge') and not capabilities['can_' + action]:
            raise EditError('role_forbidden', 'This graphics action requires a project permission')
        return capabilities

    def members(self, project_id):
        return [dict(row) for row in self.conn.execute('''SELECT id,username FROM translator_users u WHERE is_active=1
            AND (role='admin' OR EXISTS(SELECT 1 FROM translator_project_access a WHERE a.project_id=? AND a.user_id=u.id)) ORDER BY username,id''', (project_id,))]

    def require_assignee(self, project_id, uid):
        if uid is not None and not any(row['id'] == uid for row in self.members(project_id)):
            raise EditError('forbidden', 'Assignee must be an active project member')

    def asset(self, project_id, graphic_id):
        row = self.conn.execute(f'''SELECT g.*,
            {label_sql('project_graphics', 'g', 'created_by', 'cu.username')} AS creator_username,
            {label_sql('project_graphics', 'g', 'assigned_to', 'au.username')} AS assignee_username,
            (SELECT count(*) FROM project_graphic_versions v WHERE v.graphic_id=g.id
                AND NOT EXISTS(SELECT 1 FROM project_graphic_version_deletions d WHERE d.version_id=v.id)) AS version_count,
            (SELECT count(*) FROM project_graphic_comments c WHERE c.graphic_id=g.id) AS comment_count,
            (SELECT count(*) FROM task_graphic_links l JOIN translator_tasks t ON t.id=l.task_id WHERE l.graphic_id=g.id AND t.status!='resolved') AS open_task_count
            FROM project_graphics g LEFT JOIN translator_users cu ON cu.id=g.created_by
            LEFT JOIN translator_users au ON au.id=g.assigned_to WHERE g.project_id=? AND g.id=?''', (project_id, graphic_id)).fetchone()
        if row is None:
            raise EditError('not_found', 'Graphic not found in project')
        result = dict(row)
        for key in ('archived', 'purged'):
            result[key] = bool(result[key])
        return result

    def version(self, project_id, graphic_id, version_id, *, include_deleted=False):
        row = self.conn.execute(f'''SELECT v.*,
            {label_sql('project_graphic_versions', 'v', 'created_by', 'u.username')} AS creator_username
            FROM project_graphic_versions v LEFT JOIN translator_users u ON u.id=v.created_by
            WHERE v.project_id=? AND v.graphic_id=? AND v.id=?''', (project_id, graphic_id, version_id)).fetchone()
        if row is None:
            raise EditError('not_found', 'Graphic version not found in asset')
        if not include_deleted and self.conn.execute('SELECT 1 FROM project_graphic_version_deletions WHERE version_id=?', (version_id,)).fetchone():
            raise EditError('gone', 'This localized graphic version was deleted')
        return dict(row)

    def localization(self, project_id, graphic_id, selected_locale):
        row = self.conn.execute('SELECT * FROM project_graphic_localizations WHERE project_id=? AND graphic_id=? AND locale=?',
                                (project_id, graphic_id, selected_locale)).fetchone()
        return dict(row) if row else None

    def localizations(self, project_id, graphic_id):
        return [dict(row) for row in self.conn.execute('SELECT * FROM project_graphic_localizations WHERE project_id=? AND graphic_id=? ORDER BY locale', (project_id, graphic_id))]

    def ensure_localization(self, project_id, graphic_id, selected_locale):
        existing = self.localization(project_id,graphic_id,selected_locale)
        if existing:
            return existing
        if self.conn.execute('SELECT count(*) FROM project_graphic_localizations WHERE graphic_id=?',(graphic_id,)).fetchone()[0]>=MAX_LOCALIZATIONS:
            raise EditError('too_large','An asset has at most 100 language localizations')
        self.conn.execute('''INSERT INTO project_graphic_localizations(id,project_id,graphic_id,locale,updated_at) VALUES (?,?,?,?,?) ON CONFLICT(graphic_id,locale) DO NOTHING''',
                           (uuid4().hex, project_id, graphic_id, selected_locale, time()))
        return self.localization(project_id, graphic_id, selected_locale)

    def asset_tags(self, graphic_id):
        return [dict(row) for row in self.conn.execute('''SELECT t.id,t.name,t.color,t.revision FROM project_graphic_tags t
            JOIN project_graphic_tag_assignments a ON a.tag_id=t.id WHERE a.graphic_id=? ORDER BY t.name_key,t.id''', (graphic_id,))]

    def references(self, project_id, *, ids=None, q='', limit=10):
        """Name-only project references; immutable identity is never a display alias."""
        if ids is not None:
            rows = self.conn.execute('SELECT id,name,archived FROM project_graphics WHERE project_id=? AND purged=0 AND id IN ('
                + ','.join('?' for _ in ids) + ')', (project_id,*ids))
            available = {row['id']:dict(row) | {'archived':bool(row['archived'])} for row in rows}
            return [available[identity] for identity in ids if identity in available], False
        rows = [dict(row) | {'archived':bool(row['archived'])} for row in self.conn.execute('''SELECT id,name,archived
            FROM project_graphics WHERE project_id=? AND purged=0 AND archived=0
            AND (instr(storage_key(name),?)>0 OR instr(storage_key(game_path),?)>0 OR instr(id,?)>0)
            ORDER BY storage_key(name),id LIMIT ?''', (project_id,q.casefold(),q.casefold(),q.casefold(),limit+1))]
        return rows[:limit], len(rows)>limit

    @staticmethod
    def listing_scope(project_id, actor, query):
        source = (" LEFT JOIN project_graphic_versions source ON source.id=g.current_source_version_id"
                  " AND source.project_id=g.project_id AND source.graphic_id=g.id AND source.kind='source'"
                  if query['sort'] in ('size_asc', 'size_desc') else '')
        scope = ' FROM project_graphics g' + source + ' LEFT JOIN project_graphic_localizations l ON l.graphic_id=g.id AND l.locale=? WHERE g.project_id=? AND g.archived=? AND g.purged=0'
        args = [query['locale'], project_id, int(query['archived'])]
        if query['q']:
            scope += " AND (instr(storage_key(g.name),?)>0 OR instr(storage_key(g.description),?)>0 OR instr(storage_key(g.game_path),?)>0 OR instr(storage_key(g.source_text),?)>0 OR instr(storage_key(COALESCE(l.target_text,'')),?)>0 OR instr(storage_key(COALESCE(l.notes,'')),?)>0)"
            args += [query['q'].casefold()] * 6
        if query['category']:
            scope += ' AND g.category=?'
            args.append(query['category'])
        if query['tag_id']:
            scope += ' AND EXISTS(SELECT 1 FROM project_graphic_tag_assignments a WHERE a.graphic_id=g.id AND a.tag_id=?)'
            args.append(query['tag_id'])
        assigned = query['assigned_to']
        if assigned == 'unassigned':
            scope += ' AND g.assigned_to IS NULL'
        elif assigned != 'all':
            scope += ' AND g.assigned_to=?'
            args.append(actor.user_id if assigned == 'me' else assigned)
        if query['status'] == 'stale':
            scope += ' AND EXISTS(SELECT 1 FROM project_graphic_versions v WHERE v.id=l.current_version_id AND v.source_version_id!=g.current_source_version_id)'
        elif query['status'] != 'all':
            scope += " AND COALESCE(l.status,'not_started')=?"
            args.append(query['status'])
        order = {'updated': 'g.updated_at DESC,g.id DESC', 'newest': 'g.created_at DESC,g.id DESC',
                 'oldest': 'g.created_at,g.id', 'name': 'storage_key(g.name),g.id',
                 'size_asc': 'source.size IS NULL,source.size,g.id',
                 'size_desc': 'source.size IS NULL,source.size DESC,g.id'}[query['sort']]
        return scope, args, order

    def page(self, project_id, actor, query):
        scope, args, order = self.listing_scope(project_id, actor, query)
        total = self.conn.execute('SELECT count(*)' + scope, args).fetchone()[0]
        rows = self.conn.execute('SELECT g.id' + scope + ' ORDER BY ' + order + ' LIMIT ? OFFSET ?', (*args, query['limit'], query['offset']))
        return [row['id'] for row in rows], total

    def neighbors(self, project_id, actor, graphic_id, query):
        scope, args, order = self.listing_scope(project_id, actor, query)
        row = self.conn.execute('''WITH ranked AS (
            SELECT g.id, ROW_NUMBER() OVER (ORDER BY ''' + order + ''') AS position,
                COUNT(*) OVER () AS total,
                LAG(g.id) OVER (ORDER BY ''' + order + ''') AS previous_id,
                LEAD(g.id) OVER (ORDER BY ''' + order + ''') AS next_id
            ''' + scope + ''') SELECT position,total,previous_id,next_id FROM ranked WHERE id=?''',
            (*args, graphic_id)).fetchone()
        if row is not None:
            return dict(row)
        total = self.conn.execute('SELECT count(*)' + scope, args).fetchone()[0]
        return dict(position=None, total=total, previous_id=None, next_id=None)

    def child_page(self, table, project_id, graphic_id, query, *, include_tasks=True):
        if table not in ('project_graphic_versions', 'project_graphic_comments', 'project_graphic_activity'):
            raise ValueError('Code-owned child table required')
        scope = 'project_id=? AND graphic_id=?'
        if table == 'project_graphic_versions':
            scope += ' AND NOT EXISTS(SELECT 1 FROM project_graphic_version_deletions d WHERE d.version_id=project_graphic_versions.id)'
        elif table == 'project_graphic_activity' and not include_tasks:
            scope += " AND action!='task_linked'"
        total = self.conn.execute(f'SELECT count(*) FROM {table} WHERE {scope}', (project_id, graphic_id)).fetchone()[0]
        order = 'number DESC,id' if table == 'project_graphic_versions' else 'created_at,id'
        rows = [dict(row) for row in self.conn.execute(f'SELECT * FROM {table} WHERE {scope} ORDER BY {order} LIMIT ? OFFSET ?',
                                                     (project_id, graphic_id, query['limit'], query['offset']))]
        return rows, total

    def author_name(self, table, row_id, field, user_id):
        # The host portable-participant registry owns allowed table/field names.
        expression = label_sql(table, 'r', field, 'u.username')
        row = self.conn.execute(f'SELECT {expression} AS username FROM {table} r LEFT JOIN translator_users u ON u.id=? WHERE r.id=?', (user_id, row_id)).fetchone()
        return row['username'] if row else None

    def receipt(self, actor_id, operation_id, fingerprint):
        row = self.conn.execute('SELECT project_id,fingerprint,result FROM project_graphic_operations WHERE actor_id=? AND operation_id=?', (actor_id, operation_id)).fetchone()
        if row is None:
            return None
        if row['fingerprint'] != fingerprint:
            raise EditError('operation_conflict', 'Graphics operation already belongs to another command')
        return self.scoped_result(actor_id, row['project_id'], json.loads(row['result']))

    def scoped_result(self, actor_id, project_id, result):
        if module_allowed(self.conn, actor_id, project_id, 'tasks'):
            return result
        def masked(value):
            if isinstance(value, dict):
                return {key: 0 if key == 'open_task_count' else [] if key == 'task_links'
                        else masked(item) for key, item in value.items()}
            if isinstance(value, list):
                return [masked(item) for item in value]
            return value
        return masked(result)

    def finish(self, actor_id, operation_id, project_id, fingerprint, result):
        self.conn.execute('INSERT INTO project_graphic_operations(actor_id,operation_id,project_id,fingerprint,result,created_at) VALUES (?,?,?,?,?,?)',
            (actor_id, operation_id, project_id, fingerprint, json.dumps(result, ensure_ascii=False, allow_nan=False), time()))

    def activity(self, actor_id, project_id, graphic_id, action, changes, version_id=None):
        self.conn.execute('''INSERT INTO project_graphic_activity(id,project_id,graphic_id,version_id,user_id,action,changes,created_at) VALUES (?,?,?,?,?,?,?,?)''',
                           (self.new_id().hex, project_id, graphic_id, version_id, actor_id, action, json.dumps(changes, ensure_ascii=False, allow_nan=False), time()))

    def notify(self, recipient, actor_id, project_id, graphic_id, version_id, comment_id, message):
        project = self.conn.execute('SELECT folder FROM projects WHERE id=?',(project_id,)).fetchone()
        snapshot = dict(version=1,project_id=project_id,project_folder=project['folder'],graphic_id=graphic_id,version_id=version_id,comment_id=comment_id)
        self.conn.execute('''INSERT INTO translator_editor_notifications(user_id,project_id,target_kind,context_snapshot,from_user_id,from_username,message)
            SELECT ?,?,'graphic',?,id,username,? FROM translator_users WHERE id=?''',
            (recipient,project_id,json.dumps(snapshot,ensure_ascii=False),message[:200],actor_id))

    def clear_actor(self, table, row_id, field):
        clear_attribution(self.conn,table,row_id,field)

    def create(self, actor_id, project_id, values):
        identity, now = self.new_id().hex, time()
        self.conn.execute('''INSERT INTO project_graphics(id,project_id,name,game_path,description,category,source_text,assigned_to,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                           (identity, project_id, values['name'], values.get('game_path',''), values.get('description',''), values.get('category',''), values.get('source_text',''), values.get('assigned_to'), actor_id, now, now))
        return identity

    def update(self, graphic_id, values, *, asset=True):
        allowed = {'name','game_path','description','category','source_text','assigned_to','archived','purged','current_source_version_id'} if asset else set()
        if not values or set(values) - allowed:
            raise ValueError('Code-owned graphics metadata fields required')
        if 'assigned_to' in values:
            clear_attribution(self.conn, 'project_graphics', graphic_id, 'assigned_to')
        columns = ','.join(key+'=?' for key in values)
        self.conn.execute(f'UPDATE project_graphics SET {columns},revision=revision+1,updated_at=? WHERE id=?', (*values.values(), time(), graphic_id))

    def create_with_source(self, actor_id, project_id, values, selected_locale, prepared):
        """Only a just-created asset is known to have no previous versions."""
        graphic_id = self.create(actor_id, project_id, values)
        version = self._insert_version(actor_id, project_id, graphic_id, 'source', selected_locale,
                                       None, prepared, number=1, return_row=True)
        # Match update() including its initial revision bump. RETURNING keeps
        # the receipt in sync with all stored defaults and SQLite coercions.
        row = self.conn.execute('''UPDATE project_graphics SET current_source_version_id=?,
            revision=revision+1, updated_at=? WHERE id=? RETURNING *''',
            (version['id'], time(), graphic_id)).fetchone()
        asset = dict(row)
        for key in ('archived', 'purged'):
            asset[key] = bool(asset[key])
        return asset, version

    def add_version(self, actor_id, project_id, graphic_id, kind, selected_locale, source_id, prepared):
        count = self.conn.execute('SELECT count(*) FROM project_graphic_versions WHERE graphic_id=?', (graphic_id,)).fetchone()[0]
        if count >= MAX_VERSIONS:
            raise EditError('too_large', 'An asset has at most 100 retained versions')
        number = self.conn.execute('SELECT COALESCE(max(number),0)+1 FROM project_graphic_versions WHERE graphic_id=?', (graphic_id,)).fetchone()[0]
        return self._insert_version(actor_id, project_id, graphic_id, kind, selected_locale,
                                    source_id, prepared, number=number)

    def _insert_version(self, actor_id, project_id, graphic_id, kind, selected_locale, source_id,
                        prepared, *, number, return_row=False):
        row = self.conn.execute('SELECT id FROM project_graphic_blobs WHERE project_id=? AND sha256=?', (project_id, prepared['sha256'])).fetchone()
        blob_id = row['id'] if row else self.new_id().hex
        if not row:
            self.capacity.require_global(prepared['size'], MAX_GLOBAL_BYTES)
            self.conn.execute('INSERT INTO project_graphic_blobs(id,project_id,sha256,mime,size,width,height,content) VALUES (?,?,?,?,?,?,?,?)',
                (blob_id, project_id, prepared['sha256'], prepared['mime'], prepared['size'], prepared['width'], prepared['height'], prepared['content']))
            self.capacity.blob_inserted(prepared['size'])
        version_id = self.new_id().hex
        cursor = self.conn.execute('''INSERT INTO project_graphic_versions(id,project_id,graphic_id,blob_id,kind,locale,number,filename,mime,size,sha256,width,height,source_version_id,created_by,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''' + (' RETURNING *' if return_row else ''),
            (version_id,project_id,graphic_id,blob_id,kind,selected_locale,number,prepared['filename'],prepared['mime'],prepared['size'],prepared['sha256'],prepared['width'],prepared['height'],source_id,actor_id,time()))
        self.capacity.version_inserted(project_id, prepared['size'])
        return dict(cursor.fetchone()) if return_row else version_id

    def image_bytes(self, project_id, graphic_id, version_id, *, include_deleted=False):
        version = self.version(project_id, graphic_id, version_id, include_deleted=include_deleted)
        if version['blob_id'] is None:
            raise EditError('gone', 'Graphic bytes were explicitly purged')
        row = self.conn.execute('SELECT content FROM project_graphic_blobs WHERE project_id=? AND id=?', (project_id, version['blob_id'])).fetchone()
        if not row:
            raise EditError('unavailable', 'Graphic image storage is incomplete')
        return bytes(row['content']), version

    def update_localization(self, row, actor_id, values):
        if not values or set(values) - {'target_text','notes','status','current_version_id','approved_version_id'}:
            raise ValueError('Code-owned localization fields required')
        clear_attribution(self.conn, 'project_graphic_localizations', row['id'], 'updated_by')
        columns = ','.join(key+'=?' for key in values)
        self.conn.execute(f'UPDATE project_graphic_localizations SET {columns},revision=revision+1,updated_by=?,updated_at=? WHERE id=?', (*values.values(),actor_id,time(),row['id']))

    def comment(self, project_id, graphic_id, comment_id):
        row = self.conn.execute('SELECT * FROM project_graphic_comments WHERE project_id=? AND graphic_id=? AND id=?', (project_id,graphic_id,comment_id)).fetchone()
        if not row:
            raise EditError('not_found', 'Comment not found in asset')
        return dict(row)

    def tasks(self, project_id, graphic_id):
        return [dict(row) for row in self.conn.execute('''SELECT l.id,l.task_id,l.version_id,l.comment_id,t.title,t.status,t.category,t.priority,t.revision
            FROM task_graphic_links l JOIN translator_tasks t ON t.id=l.task_id WHERE l.project_id=? AND l.graphic_id=? AND t.project_id=? ORDER BY l.created_at,l.id''', (project_id,graphic_id,project_id))]


class GraphicsWork(UnitOfWork):
    def __init__(self, path, *, write=False, project_byte_limit=None):
        super().__init__(path, write=write)
        self.graphics_byte_limit = project_byte_limit

    def _begin_on(self, connection):
        super()._begin_on(connection)
        byte_limit = self.graphics_byte_limit() if self.graphics_byte_limit is not None else None
        self.graphics = ProjectGraphicsRepository(self.connection, work=self, project_byte_limit=byte_limit)
        self.projects = ProjectsRepository(self.connection)
        self.tasks = TasksRepository(self.connection)
        self.edits = EditsRepository(self.connection)
        from .graphic_image_edits import GraphicImageEditsRepository
        from .ai_assistant_limits import AiAssistantLimitsRepository
        from .ai_team import AiTeamRepository
        from .graphic_ai_workflow import GraphicAiWorkflowRepository
        self.image_edits=GraphicImageEditsRepository(self.connection)
        self.assistant_limits=AiAssistantLimitsRepository(self.connection)
        self.ai_team=AiTeamRepository(self.connection)
        self.graphic_workflow=GraphicAiWorkflowRepository(self.connection)

    def commit(self):
        try:
            return super().commit()
        finally:
            self.graphics.invalidate_capacity()

    @contextmanager
    def savepoint(self, name):
        self.graphics.invalidate_capacity()
        try:
            with super().savepoint(name):
                yield
        finally:
            self.graphics.invalidate_capacity()

    def _finish_transaction(self):
        try:
            super()._finish_transaction()
        finally:
            if hasattr(self, 'graphics'):
                self.graphics.invalidate_capacity()


@contextmanager
def native_graphics_writer(work_factory):
    """Reuse a single connection across independent batches of one native import.

    Each writer(write=True) obtains a new unit of work from the normal factory.
    An idle writer holds no transaction while the next PNGs are prepared.
    Decorated contexts keep their own entry, authorization and exit hooks.
    """
    owner = get_ident()
    active = False
    connection = database = None

    @contextmanager
    def writer(*, write):
        nonlocal active, connection, database
        if write is not True or owner != get_ident() or active:
            raise ValueError('Use one native writer batch at a time on the importing thread')
        active = True
        try:
            work = work_factory(write=True)
            if type(work) is not GraphicsWork:
                with work as batch:
                    yield batch
                return
            if connection is None:
                database = work.path
                connection = connect(database)
                # Larger database pages leave too few metadata pages in the
                # default cache during a batch. Keep the WAL threshold in bytes.
                page = connection.execute('PRAGMA page_size').fetchone()[0]
                connection.execute('PRAGMA cache_size=-8192')
                connection.execute(f'PRAGMA wal_autocheckpoint={4194304 // page}')
            elif work.path != database:
                raise ValueError('Native writer database changed between batches')
            with work._using_idle_connection(connection):
                # Ordered UUIDs keep new graphic, version and activity index
                # entries together across batches. Receipts retain their IDs.
                work.graphics.new_id = uuid7
                yield work
        finally:
            active = False

    try:
        yield writer
    finally:
        owner = None
        if connection is not None:
            connection.close()
