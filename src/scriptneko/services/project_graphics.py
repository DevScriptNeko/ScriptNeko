"""Optional project graphics use cases; one authoritative transaction per command."""
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from time import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from scriptneko.domain.project_graphics import COLORS, STATES, digest, fields, identity, locale, metadata, page_query, revision, text
from scriptneko.domain.mentions import mentioned_account_ids
from scriptneko.domain.module_access import module_allowed
from .edits import EditError
from .graphic_limits import usage, MAX_PROJECT_FILES


@dataclass
class _NativeImportBatch:
    actor: object
    project_id: str
    connection: object
    source_locale: str
    username: str
    changes: int


class ProjectGraphics:
    def __init__(self, work, images, tasks=None, changed=None, notifications_changed=None):
        self.work, self.images, self.tasks_service = work, images, tasks
        self.changed, self.notifications_changed = changed, notifications_changed

    def authorize_in_work(self, work, actor, project_id, action='read'):
        identity(project_id)
        return work.graphics.authorize(actor, project_id, action)

    def authorize(self, actor, project_id, action='read'):
        with self.work() as work:
            return self.authorize_in_work(work, actor, project_id, action)

    def authorize_resource(self, actor, project_id, graphic_id, action='read'):
        with self.work() as work:
            policy = self.authorize_in_work(work,actor,project_id,action)
            self._asset(work,project_id,graphic_id)
            return policy

    def publish(self, project_id, graphic_id):
        if self.changed:
            self.changed(project_id, graphic_id)

    def _mentions(self, work, actor, project_id, graphic_id, version_id, comment_id, content, before=''):
        members = work.graphics.members(project_id)
        recipients = mentioned_account_ids(content,members)-mentioned_account_ids(before,members)-{actor.user_id}
        for recipient in sorted(recipients):
            work.graphics.notify(recipient,actor.user_id,project_id,graphic_id,version_id,comment_id,content)
            if self.notifications_changed:
                work.after_commit(lambda uid=recipient: self.notifications_changed(uid))

    def _finish(self, work, actor, project_id, operation, fingerprint, result, graphic_id=None):
        work.graphics.finish(actor.user_id, operation, project_id, fingerprint, result)
        if graphic_id is not None and hasattr(work, 'after_commit'):
            work.after_commit(lambda: self.publish(project_id, graphic_id))
        return result

    @staticmethod
    def _asset(work, project_id, graphic_id, *, active=False):
        identity(graphic_id)
        value = work.graphics.asset(project_id, graphic_id)
        if active and (value['archived'] or value['purged']):
            raise EditError('state', 'Restore the archived asset before editing it')
        return value

    @staticmethod
    def _cas(value, expected):
        revision(expected)
        if value['revision'] != expected:
            raise EditError('conflict', 'Graphic state changed; reload before saving')

    @staticmethod
    def _version(value, asset):
        result = {key: item for key, item in value.items() if key != 'blob_id'}
        result['stale'] = value['kind'] == 'localized' and value['source_version_id'] != asset['current_source_version_id']
        result['purged'] = value['blob_id'] is None
        return result

    def _localization(self, work, asset, value):
        if value is None:
            return None
        result = dict(value)
        result['stale'] = False
        result['current_review_state'] = None
        result['current_review_revision'] = None
        if value['current_version_id']:
            current = work.graphics.version(asset['project_id'], asset['id'], value['current_version_id'])
            result['stale'] = current['source_version_id'] != asset['current_source_version_id']
            result['current_review_state'] = current['review_state']
            result['current_review_revision'] = current['review_revision']
        return result

    def _graphic(self, work, project_id, graphic_id, selected_locale, actor, *, can_tasks=None):
        asset = self._asset(work, project_id, graphic_id)
        asset['tags'] = work.graphics.asset_tags(graphic_id)
        source_id = asset['current_source_version_id']
        asset['source'] = self._version(work.graphics.version(project_id, graphic_id, source_id), asset) if source_id else None
        asset['localization'] = self._localization(work, asset, work.graphics.localization(project_id, graphic_id, selected_locale))
        localization = asset['localization']
        asset['status'] = localization['status'] if localization else 'not_started'
        if can_tasks is None:
            can_tasks = module_allowed(work.connection, actor.user_id, project_id, 'tasks')
        if not can_tasks:
            asset['open_task_count'] = 0
        return asset

    @staticmethod
    def _default_locale(work, project_id, *, source=False):
        project = work.projects.get(project_id)
        return locale(project.metadata.get('source_locale' if source else 'target_locale', 'en' if source else 'pl'))

    def page(self, actor, project_id, query=None):
        parsed = page_query(query or {}, listing=True)
        with self.work() as work:
            capabilities = self.authorize_in_work(work, actor, project_id)
            parsed['locale'] = parsed['locale'] or self._default_locale(work, project_id)
            identifiers, total = work.graphics.page(project_id, actor, parsed)
            can_tasks = module_allowed(work.connection, actor.user_id, project_id, 'tasks')
            count, size = usage(work.connection, project_id)
            return dict(success=True, project_id=project_id, graphics=[self._graphic(work, project_id, item, parsed['locale'], actor, can_tasks=can_tasks) for item in identifiers],
                total=total, limit=parsed['limit'], offset=parsed['offset'], locale=parsed['locale'], capabilities=capabilities,
                members=work.graphics.members(project_id), usage=dict(files=count,bytes=size,max_files=MAX_PROJECT_FILES,max_bytes=work.graphics.capacity.max_project_bytes))

    def neighbors(self, actor, project_id, graphic_id, query=None):
        values = query or {}
        fields(values, {'q','locale','status','tag_id','assigned_to','category','archived','sort'})
        parsed = page_query(values, listing=True)
        with self.work() as work:
            self.authorize_in_work(work, actor, project_id)
            self._asset(work, project_id, graphic_id)
            parsed['locale'] = parsed['locale'] or self._default_locale(work, project_id)
            result = work.graphics.neighbors(project_id, actor, graphic_id, parsed)
            return dict(success=True, project_id=project_id, graphic_id=graphic_id, **result)

    def read(self, actor, project_id, graphic_id, selected_locale=None):
        with self.work() as work:
            capabilities = self.authorize_in_work(work, actor, project_id)
            selected_locale = locale(selected_locale) if selected_locale else self._default_locale(work, project_id)
            asset = self._graphic(work, project_id, graphic_id, selected_locale, actor)
            return dict(success=True, project_id=project_id, locale=selected_locale, graphic=asset, capabilities=capabilities, members=work.graphics.members(project_id),
                localizations=[self._localization(work,asset,row) for row in work.graphics.localizations(project_id,graphic_id)])

    def references(self, actor, project_id, query=None):
        query = {} if query is None else query
        fields(query,{'ids','q','limit'})
        ids = None
        if 'ids' in query:
            if set(query)!={'ids'} or not isinstance(query['ids'],str):
                raise EditError('invalid','Choose reference identities or search parameters')
            ids = query['ids'].split(',')
            if not 1<=len(ids)<=50 or len(set(ids))!=len(ids):
                raise EditError('invalid','Supply up to 50 unique graphic identities')
            ids = [identity(value) for value in ids]
        q = text(query.get('q',''),'q',200)
        limit = page_query({'limit':query.get('limit',10)})['limit']
        if limit>50:
            raise EditError('invalid','Graphics reference search limit is at most 50')
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            rows, more = work.graphics.references(project_id,ids=ids,q=q,limit=limit)
            return dict(success=True,project_id=project_id,references=rows,has_more=more)

    def versions(self, actor, project_id, graphic_id, query=None):
        parsed = page_query(query or {})
        with self.work() as work:
            self.authorize_in_work(work, actor, project_id)
            asset = self._asset(work, project_id, graphic_id)
            rows, total = work.graphics.child_page('project_graphic_versions',project_id,graphic_id,parsed)
            versions = []
            for row in rows:
                row['creator_username'] = work.graphics.author_name('project_graphic_versions',row['id'],'created_by',row['created_by'])
                versions.append(self._version(row,asset))
            return dict(success=True,versions=versions,total=total,**parsed)

    def image(self, actor, project_id, graphic_id, version_id, representation='preview', *, historical=False):
        identity(version_id)
        if representation not in ('thumbnail','preview','download'):
            raise EditError('invalid','Unknown graphics representation')
        with self.work() as work:
            self.authorize_in_work(work, actor, project_id)
            self._asset(work,project_id,graphic_id)
            data, before = work.graphics.image_bytes(project_id,graphic_id,version_id,include_deleted=historical)
            if len(data)!=before['size'] or sha256(data).hexdigest()!=before['sha256']:
                raise EditError('unavailable','Graphic bytes do not match immutable version evidence')
        result = self.images.render(data,representation)
        with self.work() as work:
            self.authorize_in_work(work, actor, project_id)
            current = work.graphics.version(project_id,graphic_id,version_id,include_deleted=historical)
            if current['blob_id'] != before['blob_id']:
                raise EditError('conflict','Graphic was purged while preparing its image')
        return result

    def local_edit_snapshot(self, actor, project_id, *, graphic_id, version_id,
                            expected_graphic_revision, expected_source_version_id):
        """Verified immutable full image and CAS for an explicit local editor.

        This is an internal service projection, never a public path or native
        capability. The adapter separately requires a local administrator.
        """
        identity(graphic_id);identity(version_id);identity(expected_source_version_id)
        revision(expected_graphic_revision)
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id,'edit')
            asset=self._asset(work,project_id,graphic_id,active=True)
            self._cas(asset,expected_graphic_revision)
            if asset['current_source_version_id']!=expected_source_version_id:
                raise EditError('conflict','The original graphic changed; open its current version')
            version=work.graphics.version(project_id,graphic_id,version_id)
            selected_locale=self._default_locale(work,project_id)
            if version['blob_id'] is None:
                raise EditError('not_found','Graphic version is unavailable')
            if version['kind']=='source' and version_id!=expected_source_version_id:
                raise EditError('conflict','Choose the current original before editing')
            if version['kind']=='localized' and (version['source_version_id']!=expected_source_version_id or version['locale']!=selected_locale):
                raise EditError('conflict','Choose a version for the current original and project language')
            data,before=work.graphics.image_bytes(project_id,graphic_id,version_id)
        if len(data)!=before['size'] or sha256(data).hexdigest()!=before['sha256']:
            raise EditError('unavailable','Graphic bytes do not match immutable version evidence')
        return dict(content=data,mime=before['mime'],sha256=before['sha256'],locale=selected_locale)

    def version(self, actor, project_id, graphic_id, version_id, *, historical=False):
        identity(version_id)
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            asset = self._asset(work,project_id,graphic_id)
            return dict(success=True,version=self._version(work.graphics.version(project_id,graphic_id,version_id,include_deleted=historical),asset))

    def image_chunk(self,actor,project_id,graphic_id,version_id,offset,limit=49152):
        """Bounded original-byte projection without rehashing 32 MiB per chunk.

        Blob/version evidence was verified at intake and is immutable in SQLite.
        Clients verify the announced whole-image digest after assembling chunks.
        """
        identity(version_id)
        if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=49152:
            raise EditError('invalid','Supply a byte offset and a chunk size up to 48 KiB')
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            self._asset(work,project_id,graphic_id)
            version=work.graphics.version(project_id,graphic_id,version_id)
            if version['blob_id'] is None:
                raise EditError('gone','Graphic image bytes were purged')
            if offset>=version['size']:
                raise EditError('invalid','Offset is outside the immutable image')
            row=work.connection.execute('''SELECT sha256,mime,size,substr(content,?,?) AS content FROM project_graphic_blobs
                WHERE project_id=? AND id=?''',(offset+1,limit,project_id,version['blob_id'])).fetchone()
            if row is None or any(row[key]!=version[key] for key in ('sha256','mime','size')):
                raise EditError('unavailable','Graphic blob and version evidence disagree')
            content=row['content']
            if len(content)!=min(limit,version['size']-offset):
                raise EditError('unavailable','Graphic image chunk is incomplete')
            return content,version['mime'],version['sha256'],version['size']

    def comment(self,actor,project_id,graphic_id,comment_id):
        identity(comment_id)
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            self._asset(work,project_id,graphic_id)
            return dict(success=True,comment=self._comment(work,actor,work.graphics.comment(project_id,graphic_id,comment_id)))

    def activity_event(self,actor,project_id,graphic_id,event_id):
        identity(event_id)
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            self._asset(work,project_id,graphic_id)
            row=work.connection.execute('SELECT * FROM project_graphic_activity WHERE project_id=? AND graphic_id=? AND id=?',
                (project_id,graphic_id,event_id)).fetchone()
            if row is None:
                raise EditError('not_found','Graphics audit event not found')
            if row['action'] == 'task_linked' and not module_allowed(work.connection, actor.user_id, project_id, 'tasks'):
                raise EditError('not_found', 'Graphics audit event not found')
            result=dict(row);result['changes']=json.loads(result['changes'])
            result['username']=work.graphics.author_name('project_graphic_activity',result['id'],'user_id',result['user_id'])
            return dict(success=True,event=result)

    @staticmethod
    def _import_metadata(values):
        fields(values, {'operation_id','name','game_path','description','category','source_text','locale','assigned_to'}, {'operation_id','name'})
        operation = identity(values['operation_id'])
        desired = metadata(values)
        if 'locale' in values and type(values['locale']) is not str:
            raise EditError('invalid','Graphic locale must be a language code')
        requested_locale = locale(values['locale']) if values.get('locale') else None
        return operation, desired, requested_locale

    def _import_request(self, project_id, values, filename, source_digest):
        operation, desired, requested_locale = self._import_metadata(values)
        filename = text(filename, 'filename', 255, required=True)
        if any(char in filename for char in ('/','\\','\r','\n')):
            raise EditError('invalid','Supply an image filename without a path')
        if type(source_digest) is not str or re.fullmatch(r'[a-f0-9]{64}',source_digest) is None:
            raise EditError('invalid','A canonical image SHA-256 digest is required')
        fingerprint = digest(['import',project_id,desired,requested_locale,filename,source_digest])
        return operation, desired, requested_locale, fingerprint

    @contextmanager
    def native_import_batch(self, work, actor, project_id):
        """Reuse edit authorization only during a single native writer loop."""
        if getattr(work, '_native_graphics_batch', None) is not None:
            raise ValueError('Nested native graphics batches are not supported')
        # A savepoint requires an active writer and prevents a premature
        # work.commit(). Rollback also discards queued change notifications.
        with work.savepoint('native_graphics'):
            self.authorize_in_work(work, actor, project_id, 'edit')
            metadata = work.projects.get(project_id).metadata
            locale(metadata.get('target_locale', 'pl'))
            username = work.connection.execute('SELECT username FROM translator_users WHERE id=?',
                                               (actor.user_id,)).fetchone()[0]
            work._native_graphics_batch = _NativeImportBatch(
                actor, project_id, work.connection, locale(metadata.get('source_locale', 'en')),
                username, work.connection.total_changes)
            try:
                yield
            finally:
                del work._native_graphics_batch

    def _import_receipt(self, work, actor, project_id, values, filename, source_digest, *, batch=None):
        operation, desired, requested_locale, fingerprint = self._import_request(project_id,values,filename,source_digest)
        if batch is None:
            self.authorize_in_work(work,actor,project_id,'edit')
            selected_locale = requested_locale or self._default_locale(work,project_id,source=True)
        else:
            selected_locale = requested_locale or batch.source_locale
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        return operation, desired, selected_locale, fingerprint, receipt

    def import_asset_receipt_in_work(self, work, actor, project_id, values, *, filename, source_digest):
        """Resolve an existing normal import without consuming image cache bytes.

        A native host supplies its sealed PNG digest and the exact original
        command. It receives only an authorized, matching operation receipt;
        an absent receipt grants no permission to skip image preparation.
        """
        return self._import_receipt(work,actor,project_id,values,filename,source_digest)[-1]

    def import_asset_prepared_in_work(self, work, actor, project_id, values, prepared):
        batch = getattr(work, '_native_graphics_batch', None)
        if batch is not None:
            if not work.write or work.connection is not batch.connection or not work.connection.in_transaction:
                raise ValueError('Native graphics batch lost its writer transaction')
            # Any unrelated write could change permissions or project metadata.
            # In that case use the normal per-command authorization and reads.
            if (actor is not batch.actor or project_id != batch.project_id
                    or work.connection.total_changes != batch.changes):
                batch = None
        operation, desired, selected_locale, fingerprint, receipt = self._import_receipt(
            work,actor,project_id,values,prepared['filename'],prepared['sha256'],batch=batch)
        if receipt:
            return receipt
        work.graphics.require_assignee(project_id,desired.get('assigned_to'))
        work.graphics.require_capacity(project_id,1,prepared['size'])
        if batch is not None and desired.get('assigned_to') is None:
            graphic, version = work.graphics.create_with_source(
                actor.user_id, project_id, desired, selected_locale, prepared)
            graphic_id, version_id = graphic['id'], version['id']
            # No tags, tasks, localizations or portable attributions can refer
            # to these new IDs. Retain the complete ordinary receipt shape.
            version['creator_username'] = batch.username
            graphic.update(creator_username=batch.username, assignee_username=None, version_count=1,
                           comment_count=0, open_task_count=0, tags=[], source=self._version(version, graphic),
                           localization=None, status='not_started')
        else:
            graphic_id = work.graphics.create(actor.user_id,project_id,desired)
            version_id = work.graphics.add_version(actor.user_id,project_id,graphic_id,'source',selected_locale,None,prepared)
            work.graphics.update(graphic_id,{'current_source_version_id':version_id})
            graphic = self._graphic(work,project_id,graphic_id,self._default_locale(work,project_id),actor)
        work.graphics.activity(actor.user_id,project_id,graphic_id,'imported',{'name':desired['name'],'sha256':prepared['sha256']},version_id)
        result = dict(success=True,operation_id=operation,graphic=graphic,version=dict(graphic['source']))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        if batch is not None:
            batch.changes = work.connection.total_changes
        return result

    def import_asset(self, actor, project_id, values, stream, filename):
        self._import_metadata(values)
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id,'edit')
        prepared = self.images.prepare(stream,filename)
        with self.work(write=True) as work:
            result = self.import_asset_prepared_in_work(work, actor, project_id, values, prepared)
            work.commit()
            return result

    def update_in_work(self, work, actor, project_id, graphic_id, body):
        fields(body,{'operation_id','expected_revision','name','game_path','description','category','source_text','assigned_to'},{'operation_id','expected_revision'})
        operation, expected = identity(body['operation_id']), revision(body['expected_revision'])
        desired = metadata(body)
        if not desired:
            raise EditError('invalid','Supply graphic metadata to update')
        fingerprint = digest(['metadata',project_id,graphic_id,body])
        self.authorize_in_work(work,actor,project_id,'edit')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id,active=True)
        self._cas(asset,expected)
        if 'assigned_to' in desired:
            work.graphics.require_assignee(project_id,desired['assigned_to'])
        changes = {key:value for key,value in desired.items() if asset[key]!=value}
        if changes:
            work.graphics.update(graphic_id,changes)
            work.graphics.activity(actor.user_id,project_id,graphic_id,'metadata_updated',{key:{'before':asset[key],'after':value} for key,value in changes.items()})
        result = dict(success=True,operation_id=operation,graphic=self._graphic(work,project_id,graphic_id,self._default_locale(work,project_id),actor))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id if changes else None)
        return result

    def update(self, actor, project_id, graphic_id, body):
        with self.work(write=True) as work:
            result = self.update_in_work(work, actor, project_id, graphic_id, body)
            work.commit()
            return result

    def upload_version_prepared_in_work(self, work, actor, project_id, graphic_id, values, prepared):
        fields(values,{'operation_id','expected_revision','kind','locale','source_version_id'},{'operation_id','expected_revision','kind'})
        operation, expected = identity(values['operation_id']), revision(values['expected_revision'])
        kind = values['kind']
        if kind not in ('source','localized'):
            raise EditError('invalid','Choose source or localized version')
        if 'locale' in values and type(values['locale']) is not str:
            raise EditError('invalid','Graphic locale must be a language code')
        self.authorize_in_work(work,actor,project_id,'edit')
        self._asset(work,project_id,graphic_id)
        selected_locale = locale(values['locale']) if values.get('locale') else self._default_locale(work,project_id,source=kind=='source')
        source_id = identity(values.get('source_version_id')) if kind=='localized' else None
        if kind=='source' and values.get('source_version_id'):
            raise EditError('invalid','An original does not have a source version')
        fingerprint = digest(['version',project_id,graphic_id,values,prepared['filename'],prepared['sha256']])
        self.authorize_in_work(work,actor,project_id,'edit')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id,active=True)
        self._cas(asset,expected)
        if source_id:
            source = work.graphics.version(project_id,graphic_id,source_id)
            if source['kind']!='source' or source['blob_id'] is None:
                raise EditError('invalid','Choose an original version from this asset')
            if selected_locale == source['locale']:
                raise EditError('invalid','A localization language must differ from its original')
        work.graphics.require_capacity(project_id,1,prepared['size'])
        version_id = work.graphics.add_version(actor.user_id,project_id,graphic_id,kind,selected_locale,source_id,prepared)
        if kind=='source':
            work.graphics.update(graphic_id,{'current_source_version_id':version_id})
            for localization in work.graphics.localizations(project_id, graphic_id):
                if localization['current_version_id'] and localization['status'] != 'todo':
                    work.graphics.update_localization(localization,actor.user_id,{'status':'todo'})
                    work.graphics.activity(actor.user_id,project_id,graphic_id,'localization_status_updated',
                        {'locale':localization['locale'],'changes':{'status':{'before':localization['status'],'after':'todo'}},
                         'reason':'source_changed'},localization['current_version_id'])
        else:
            state = work.graphics.ensure_localization(project_id,graphic_id,selected_locale)
            work.graphics.update_localization(state,actor.user_id,{'current_version_id':version_id,'status':'in_progress'})
            work.graphics.update(graphic_id,{'name':asset['name']})
        work.graphics.activity(actor.user_id,project_id,graphic_id,'source_added' if kind=='source' else 'localization_uploaded',{'locale':selected_locale,'sha256':prepared['sha256']},version_id)
        asset = self._graphic(work,project_id,graphic_id,selected_locale,actor)
        result = dict(success=True,operation_id=operation,graphic=asset,version=self._version(work.graphics.version(project_id,graphic_id,version_id),asset))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        return result

    def upload_version(self, actor, project_id, graphic_id, values, stream, filename):
        fields(values,{'operation_id','expected_revision','kind','locale','source_version_id'},{'operation_id','expected_revision','kind'})
        identity(values['operation_id']); revision(values['expected_revision'])
        kind = values['kind']
        if kind not in ('source','localized'):
            raise EditError('invalid','Choose source or localized version')
        if 'locale' in values and type(values['locale']) is not str:
            raise EditError('invalid','Graphic locale must be a language code')
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id,'edit')
            self._asset(work,project_id,graphic_id)
            if values.get('locale'):
                locale(values['locale'])
        if kind=='localized':
            identity(values.get('source_version_id'))
        if kind=='source' and values.get('source_version_id'):
            raise EditError('invalid','An original does not have a source version')
        prepared = self.images.prepare(stream,filename)
        with self.work(write=True) as work:
            result = self.upload_version_prepared_in_work(work, actor, project_id, graphic_id, values, prepared)
            work.commit()
            return result

    def delete_version_in_work(self, work, actor, project_id, graphic_id, version_id, body):
        """Withdraw a localization without destroying historical referenced bytes.

        Current/approved pointers are cleared explicitly; older images are never
        silently restored. The asset clock fences pending AI and local edits.
        """
        guards = {'operation_id','expected_revision','expected_review_revision','expected_localization_revision'}
        fields(body, guards, guards)
        operation = identity(body['operation_id']); identity(version_id)
        expected = revision(body['expected_revision'])
        expected_review = revision(body['expected_review_revision'])
        expected_localization = revision(body['expected_localization_revision'])
        self.authorize_in_work(work,actor,project_id,'edit')
        version = work.graphics.version(project_id,graphic_id,version_id,include_deleted=True)
        if version['kind'] != 'localized':
            raise EditError('state','Original graphic versions cannot be deleted')
        if version['review_state'] == 'approved':
            self.authorize_in_work(work,actor,project_id,'review')
        fingerprint = digest(['delete_version',project_id,graphic_id,version_id,body])
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id,active=True)
        self._cas(asset,expected)
        if version['review_revision'] != expected_review:
            raise EditError('conflict','The graphic version review changed')
        # A different operation cannot re-delete or reactivate a tombstone.
        work.graphics.version(project_id,graphic_id,version_id)
        localized = work.graphics.localization(project_id,graphic_id,version['locale'])
        if (localized['revision'] if localized else 0) != expected_localization:
            raise EditError('conflict','The graphic localization changed')
        changes = {}
        if localized:
            current = localized['current_version_id'] == version_id
            approved = localized['approved_version_id'] == version_id
            if current:
                changes.update(current_version_id=None,status='todo')
            if approved:
                changes['approved_version_id'] = None
                if localized['status'] == 'approved':
                    changes['status'] = 'todo'
            if changes:
                work.graphics.update_localization(localized,actor.user_id,changes)
        work.connection.execute('''INSERT INTO project_graphic_version_deletions
            (id,project_id,graphic_id,version_id,created_at) VALUES (?,?,?,?,?)''',
            (uuid4().hex,project_id,graphic_id,version_id,time()))
        work.graphics.update(graphic_id,{'name':asset['name']})
        work.graphics.activity(actor.user_id,project_id,graphic_id,'version_deleted',
            {'locale':version['locale']},version_id)
        result = dict(success=True,operation_id=operation,
            graphic=self._graphic(work,project_id,graphic_id,self._default_locale(work,project_id),actor))
        return self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)

    def delete_version(self, actor, project_id, graphic_id, version_id, body):
        with self.work(write=True) as work:
            result = self.delete_version_in_work(work,actor,project_id,graphic_id,version_id,body)
            work.commit()
            return result

    def localization_in_work(self, work, actor, project_id, graphic_id, selected_locale, body):
        fields(body,{'operation_id','expected_revision','expected_graphic_revision','expected_source_version_id',
                     'expected_version_id','expected_review_revision','target_text','notes','status'},
               {'operation_id','expected_revision'})
        operation, expected, selected_locale = identity(body['operation_id']),revision(body['expected_revision']),locale(selected_locale)
        desired = {key:text(body[key],key,20000) for key in ('target_text','notes') if key in body}
        status = body.get('status')
        if 'status' in body:
            if status not in STATES:
                raise EditError('invalid','Choose a canonical graphic work status')
            required = {'expected_graphic_revision','expected_source_version_id','expected_version_id','expected_review_revision'}
            if not required <= set(body):
                raise EditError('invalid','Work status requires graphic, original, current version and review revisions')
            version_id = identity(body['expected_version_id']) if body['expected_version_id'] is not None else None
            review_revision = revision(body['expected_review_revision']) if body['expected_review_revision'] is not None else None
            if (version_id is None) != (review_revision is None):
                raise EditError('invalid','Current version and review revision must both be present or null')
            desired['status'] = status
        elif 'expected_version_id' in body or 'expected_review_revision' in body:
            raise EditError('invalid','Version review guards belong to a work status command')
        if not desired:
            raise EditError('invalid','Supply localization text, notes or work status')
        self.authorize_in_work(work,actor,project_id,'review' if status=='approved' else 'edit')
        if status=='approved' and any(key in desired for key in ('target_text','notes')):
            self.authorize_in_work(work,actor,project_id,'edit')
        fingerprint = digest(['localization',project_id,graphic_id,selected_locale,body])
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id,active=True)
        if 'expected_graphic_revision' in body:
            self._cas(asset,body['expected_graphic_revision'])
        if 'expected_source_version_id' in body and identity(body['expected_source_version_id']) != asset['current_source_version_id']:
            raise EditError('conflict','The graphic original changed after analysis')
        state = work.graphics.ensure_localization(project_id,graphic_id,selected_locale)
        self._cas(state,expected)
        reviewed = False
        if 'status' in desired:
            current = work.graphics.version(project_id,graphic_id,state['current_version_id']) if state['current_version_id'] else None
            if (state['current_version_id'] != version_id
                    or (current['review_revision'] if current else None) != review_revision):
                raise EditError('conflict','The current localization image or review changed')
            if status in ('in_review','approved'):
                if current is None or current['kind']!='localized' or current['blob_id'] is None:
                    raise EditError('state','This work status requires an existing localized image')
                if current['source_version_id'] != asset['current_source_version_id']:
                    raise EditError('conflict','Upload a localization of the current original before review')
                if current['review_state'] in ('draft','changes_requested'):
                    current = self._review_transition(work,actor,project_id,graphic_id,current,asset['current_source_version_id'],'in_review','')
                    reviewed = True
                if status=='approved' and current['review_state']!='approved':
                    self._review_transition(work,actor,project_id,graphic_id,current,asset['current_source_version_id'],'approved','')
                    reviewed = True
                state = work.graphics.localization(project_id,graphic_id,selected_locale)
                if status=='approved' and state['approved_version_id'] != current['id']:
                    work.graphics.update_localization(state,actor.user_id,{'approved_version_id':current['id']})
                    work.graphics.activity(actor.user_id,project_id,graphic_id,'approval_reaffirmed',
                        {'before':state['approved_version_id'],'after':current['id']},current['id'])
                    state = work.graphics.localization(project_id,graphic_id,selected_locale)
                    reviewed = True
        changes = {key:value for key,value in desired.items() if state[key]!=value}
        if changes:
            work.graphics.update_localization(state,actor.user_id,changes)
            work.graphics.activity(actor.user_id,project_id,graphic_id,'localization_text_updated',{'locale':selected_locale,'changes':{key:{'before':state[key],'after':value} for key,value in changes.items()}})
        result = dict(success=True,operation_id=operation,localization=self._localization(work,asset,work.graphics.localization(project_id,graphic_id,selected_locale)),graphic=self._graphic(work,project_id,graphic_id,selected_locale,actor))
        return self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id if changes or reviewed else None)

    def localization(self, actor, project_id, graphic_id, selected_locale, body):
        with self.work(write=True) as work:
            result = self.localization_in_work(work,actor,project_id,graphic_id,selected_locale,body)
            work.commit()
            return result

    def _review_transition(self, work, actor, project_id, graphic_id, version, source_id, state, reason):
        version_id, expected = version['id'], version['review_revision']
        transitions = {'draft':{'in_review'},'changes_requested':{'in_review'},'in_review':{'approved','changes_requested'},'approved':{'changes_requested'}}
        if state not in transitions[version['review_state']]:
            raise EditError('state','This review transition is not allowed')
        work.graphics.clear_actor('project_graphic_versions',version_id,'reviewed_by')
        work.connection.execute('UPDATE project_graphic_versions SET review_state=?,review_revision=review_revision+1,review_reason=?,reviewed_by=?,reviewed_at=? WHERE id=?', (state,reason,actor.user_id,time(),version_id))
        work.connection.execute('INSERT INTO project_graphic_reviews(id,project_id,graphic_id,version_id,source_version_id,state,reason,user_id,revision,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
            (uuid4().hex,project_id,graphic_id,version_id,source_id,state,reason,actor.user_id,expected+1,time()))
        localization = work.graphics.ensure_localization(project_id,graphic_id,version['locale'])
        changes = {}
        if localization['current_version_id']==version_id:
            changes['status'] = 'todo' if state=='changes_requested' else state
        if state=='approved':
            changes['approved_version_id'] = version_id
        elif state=='changes_requested' and localization['approved_version_id']==version_id:
            changes['approved_version_id'] = None
        if changes:
            work.graphics.update_localization(localization,actor.user_id,changes)
        work.graphics.activity(actor.user_id,project_id,graphic_id,'reviewed',{'before':version['review_state'],'after':state,'reason':reason},version_id)
        return work.graphics.version(project_id,graphic_id,version_id)

    def review_in_work(self, work, actor, project_id, graphic_id, version_id, body):
        fields(body,{'operation_id','expected_revision','expected_source_version_id','state','reason'}, {'operation_id','expected_revision','expected_source_version_id','state'})
        operation, expected = identity(body['operation_id']),revision(body['expected_revision'])
        identity(version_id)
        source_id, state = identity(body['expected_source_version_id']),body['state']
        if state not in ('in_review','approved','changes_requested'):
            raise EditError('invalid','Invalid version review decision')
        reason = text(body.get('reason',''),'reason',10000,required=state=='changes_requested')
        fingerprint = digest(['review',project_id,graphic_id,version_id,body])
        self.authorize_in_work(work,actor,project_id,'edit' if state=='in_review' else 'review')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id,active=True)
        version = work.graphics.version(project_id,graphic_id,version_id)
        if version['kind']!='localized' or version['blob_id'] is None:
            raise EditError('state','Review requires an existing localized image')
        if version['review_revision']!=expected or source_id!=asset['current_source_version_id']:
            raise EditError('conflict','Version or original changed before review')
        if state in ('in_review','approved') and version['source_version_id']!=source_id:
            raise EditError('conflict','A localization of an old original cannot enter current review or approval')
        self._review_transition(work,actor,project_id,graphic_id,version,source_id,state,reason)
        asset = self._graphic(work,project_id,graphic_id,version['locale'],actor)
        result = dict(success=True,operation_id=operation,version=self._version(work.graphics.version(project_id,graphic_id,version_id),asset),graphic=asset)
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        return result

    def review(self, actor, project_id, graphic_id, version_id, body):
        with self.work(write=True) as work:
            result = self.review_in_work(work, actor, project_id, graphic_id, version_id, body)
            work.commit()
            return result

    def _comment(self, work, actor, row, policy=None):
        policy = policy or work.graphics.authorize(actor,row['project_id'])
        return row | dict(username=work.graphics.author_name('project_graphic_comments',row['id'],'user_id',row['user_id']),can_edit=row['user_id']==actor.user_id or policy['can_purge'])

    def comments(self, actor, project_id, graphic_id, query=None):
        parsed = page_query(query or {})
        with self.work() as work:
            policy = self.authorize_in_work(work,actor,project_id)
            self._asset(work,project_id,graphic_id)
            rows, total = work.graphics.child_page('project_graphic_comments',project_id,graphic_id,parsed)
            return dict(success=True,comments=[self._comment(work,actor,row,policy) for row in rows],total=total,**parsed)

    def add_comment_in_work(self, work, actor, project_id, graphic_id, body):
        fields(body,{'operation_id','body','version_id'},{'operation_id','body'})
        operation, content = identity(body['operation_id']),text(body['body'],'body',10000,required=True)
        version_id = identity(body['version_id']) if body.get('version_id') is not None else None
        fingerprint = digest(['comment',project_id,graphic_id,body])
        self.authorize_in_work(work,actor,project_id,'comment')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        self._asset(work,project_id,graphic_id,active=True)
        if version_id:
            work.graphics.version(project_id,graphic_id,version_id)
        if work.connection.execute('SELECT count(*) FROM project_graphic_comments WHERE graphic_id=?',(graphic_id,)).fetchone()[0]>=10000:
            raise EditError('too_large','An asset has at most 10000 comments')
        comment_id, now = uuid4().hex,time()
        work.connection.execute('INSERT INTO project_graphic_comments(id,project_id,graphic_id,version_id,body,user_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)', (comment_id,project_id,graphic_id,version_id,content,actor.user_id,now,now))
        work.graphics.activity(actor.user_id,project_id,graphic_id,'comment_added',{'comment_id':comment_id},version_id)
        self._mentions(work,actor,project_id,graphic_id,version_id,comment_id,content)
        result = dict(success=True,operation_id=operation,comment=self._comment(work,actor,work.graphics.comment(project_id,graphic_id,comment_id)))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        return result

    def add_comment(self, actor, project_id, graphic_id, body):
        with self.work(write=True) as work:
            result = self.add_comment_in_work(work, actor, project_id, graphic_id, body)
            work.commit()
            return result

    def edit_comment_in_work(self, work, actor, project_id, graphic_id, comment_id, body):
        fields(body,{'operation_id','expected_revision','body'},{'operation_id','expected_revision','body'})
        operation, expected = identity(body['operation_id']),revision(body['expected_revision'])
        identity(comment_id)
        content = text(body['body'],'body',10000,required=True)
        fingerprint = digest(['comment_edit',project_id,graphic_id,comment_id,body])
        policy = self.authorize_in_work(work,actor,project_id,'comment')
        self._asset(work,project_id,graphic_id,active=True)
        row = work.graphics.comment(project_id,graphic_id,comment_id)
        if row['user_id']!=actor.user_id and not policy['can_purge']:
            raise EditError('forbidden','Only the comment author or administrator can edit it')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        self._cas(row,expected)
        work.connection.execute('UPDATE project_graphic_comments SET body=?,revision=revision+1,updated_at=? WHERE id=?',(content,time(),comment_id))
        work.graphics.activity(actor.user_id,project_id,graphic_id,'comment_edited',{'comment_id':comment_id,'before':row['body'],'after':content},row['version_id'])
        self._mentions(work,actor,project_id,graphic_id,row['version_id'],comment_id,content,row['body'])
        result = dict(success=True,operation_id=operation,comment=self._comment(work,actor,work.graphics.comment(project_id,graphic_id,comment_id)))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        return result

    def edit_comment(self, actor, project_id, graphic_id, comment_id, body):
        with self.work(write=True) as work:
            result = self.edit_comment_in_work(work, actor, project_id, graphic_id, comment_id, body)
            work.commit()
            return result

    def tags(self, actor, project_id, query=None):
        query = query or {}
        fields(query,{'q','limit','offset'})
        parsed = page_query({key:value for key,value in query.items() if key!='q'})
        name = text(query.get('q',''),'q',80).casefold()
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            scope, args = ' WHERE project_id=?', [project_id]
            if name:
                scope += ' AND instr(name_key,?)>0'
                args.append(name)
            total = work.connection.execute('SELECT count(*) FROM project_graphic_tags'+scope,args).fetchone()[0]
            rows = [dict(row) for row in work.connection.execute('SELECT id,name,color,revision FROM project_graphic_tags'+scope+' ORDER BY name_key,id LIMIT ? OFFSET ?',(*args,parsed['limit'],parsed['offset']))]
            return dict(success=True,tags=rows,total=total,**parsed)

    def create_tag_in_work(self, work, actor, project_id, body):
        fields(body,{'operation_id','name','color'},{'operation_id','name','color'})
        operation, name = identity(body['operation_id']),text(body['name'],'name',80,required=True)
        if body['color'] not in COLORS:
            raise EditError('invalid','Choose a supported graphics tag color')
        fingerprint = digest(['tag_create',project_id,body])
        self.authorize_in_work(work,actor,project_id,'edit')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        if work.connection.execute('SELECT 1 FROM project_graphic_tags WHERE project_id=? AND name_key=?',(project_id,name.casefold())).fetchone():
            raise EditError('conflict','A graphics tag with this normalized name exists')
        if work.connection.execute('SELECT count(*) FROM project_graphic_tags WHERE project_id=?',(project_id,)).fetchone()[0]>=1000:
            raise EditError('too_large','A project has at most 1000 graphics tags')
        tag_id = uuid4().hex
        work.connection.execute('INSERT INTO project_graphic_tags(id,project_id,name,name_key,color,created_by,created_at) VALUES (?,?,?,?,?,?,?)',(tag_id,project_id,name,name.casefold(),body['color'],actor.user_id,time()))
        result = dict(success=True,operation_id=operation,tag=dict(id=tag_id,name=name,color=body['color'],revision=0))
        self._finish(work,actor,project_id,operation,fingerprint,result)
        work.after_commit(lambda:self.publish(project_id,None))
        return result

    def create_tag(self, actor, project_id, body):
        with self.work(write=True) as work:
            result = self.create_tag_in_work(work, actor, project_id, body)
            work.commit()
            return result

    def assign_tags_in_work(self, work, actor, project_id, graphic_id, body):
        fields(body,{'operation_id','expected_revision','tag_ids'},{'operation_id','expected_revision','tag_ids'})
        operation, expected = identity(body['operation_id']),revision(body['expected_revision'])
        tag_ids = body['tag_ids']
        if type(tag_ids) is not list or len(tag_ids)>20 or any(type(item) is not str for item in tag_ids) or len(set(tag_ids))!=len(tag_ids):
            raise EditError('invalid','Supply up to 20 unique graphics tag IDs')
        for item in tag_ids:
            identity(item)
        fingerprint = digest(['tag_assignment',project_id,graphic_id,body])
        self.authorize_in_work(work,actor,project_id,'edit')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id,active=True)
        if asset['tag_revision']!=expected:
            raise EditError('conflict','Graphics tags changed; reload before saving')
        for tag_id in tag_ids:
            if not work.connection.execute('SELECT 1 FROM project_graphic_tags WHERE project_id=? AND id=?',(project_id,tag_id)).fetchone():
                raise EditError('not_found','Tag not found in project')
        before = [item['id'] for item in work.graphics.asset_tags(graphic_id)]
        if set(before)==set(tag_ids):
            result = dict(success=True,operation_id=operation,tag_revision=expected,tags=work.graphics.asset_tags(graphic_id))
            self._finish(work,actor,project_id,operation,fingerprint,result)
            return result
        work.connection.execute('DELETE FROM project_graphic_tag_assignments WHERE graphic_id=?',(graphic_id,))
        for tag_id in tag_ids:
            work.connection.execute('INSERT INTO project_graphic_tag_assignments(id,project_id,graphic_id,tag_id,assigned_by,created_at) VALUES (?,?,?,?,?,?)',(uuid4().hex,project_id,graphic_id,tag_id,actor.user_id,time()))
        work.connection.execute('UPDATE project_graphics SET tag_revision=tag_revision+1 WHERE id=?',(graphic_id,))
        work.graphics.activity(actor.user_id,project_id,graphic_id,'tags_changed',{'before':before,'after':tag_ids})
        result = dict(success=True,operation_id=operation,tag_revision=expected+1,tags=work.graphics.asset_tags(graphic_id))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        return result

    def assign_tags(self, actor, project_id, graphic_id, body):
        with self.work(write=True) as work:
            result = self.assign_tags_in_work(work, actor, project_id, graphic_id, body)
            work.commit()
            return result

    def task_links(self, actor, project_id, graphic_id):
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            self._asset(work,project_id,graphic_id)
            return dict(success=True,tasks=(work.graphics.tasks(project_id,graphic_id)
                if module_allowed(work.connection, actor.user_id, project_id, 'tasks') else []))

    def task_in_work(self, work, actor, project_id, graphic_id, body):
        fields(body,{'operation_id','version_id','comment_id','task_id','task'},{'operation_id'})
        operation = identity(body['operation_id'])
        if ('task_id' in body)==('task' in body):
            raise EditError('invalid','Choose an existing task or supply a new task')
        version_id = identity(body['version_id']) if body.get('version_id') else None
        comment_id = identity(body['comment_id']) if body.get('comment_id') else None
        fingerprint = digest(['task_link',project_id,graphic_id,body])
        self.authorize_in_work(work,actor,project_id,'comment')
        work.tasks.authorize(actor, project_id)
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        self._asset(work,project_id,graphic_id,active=True)
        if version_id:
            work.graphics.version(project_id,graphic_id,version_id)
        if comment_id:
            comment = work.graphics.comment(project_id,graphic_id,comment_id)
            if version_id and comment['version_id'] not in (None,version_id):
                raise EditError('invalid','Task comment and version have different context')
        if len(work.graphics.tasks(project_id,graphic_id))>=100:
            raise EditError('too_large','An asset has at most 100 linked tasks')
        if 'task' in body:
            if self.tasks_service is None:
                raise EditError('unavailable','Task creation is unavailable')
            fields(body['task'],{'title','body','category','assigned_to','assign_everyone','priority','due_date','labels','progress','checklist','kind','poll_options'},{'title'})
            command = body['task'] | dict(command_version=2,operation_id=uuid5(NAMESPACE_URL,'graphic-task:'+project_id+':'+operation).hex)
            result = self.tasks_service.mutate_in_work(work,actor,project_id,'create',command)
            task_id = result['task_id']
        else:
            task_id = body['task_id']
            if type(task_id) is not int or not 0 < task_id < (1 << 53):
                raise EditError('invalid','A positive task ID is required')
            if not work.tasks.get(project_id,task_id):
                raise EditError('not_found','Task not found in project')
        if work.connection.execute('SELECT 1 FROM task_graphic_links WHERE graphic_id=? AND task_id=?',(graphic_id,task_id)).fetchone():
            raise EditError('conflict','Task is already linked to this graphic')
        link_id = uuid4().hex
        work.connection.execute('INSERT INTO task_graphic_links(id,project_id,graphic_id,task_id,version_id,comment_id,created_by,created_at) VALUES (?,?,?,?,?,?,?,?)',(link_id,project_id,graphic_id,task_id,version_id,comment_id,actor.user_id,time()))
        work.graphics.activity(actor.user_id,project_id,graphic_id,'task_linked',{'task_id':task_id,'comment_id':comment_id},version_id)
        result = dict(success=True,operation_id=operation,link=dict(id=link_id,graphic_id=graphic_id,task_id=task_id,version_id=version_id,comment_id=comment_id))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        if 'task_id' in body and self.tasks_service is not None:
            work.after_commit(lambda: self.tasks_service.emit(project_id,'task_updated',{'task_id':task_id}))
        return result

    def task(self, actor, project_id, graphic_id, body):
        with self.work(write=True) as work:
            result = self.task_in_work(work, actor, project_id, graphic_id, body)
            work.commit()
            return result

    def archive_in_work(self, work, actor, project_id, graphic_id, body):
        fields(body,{'operation_id','expected_revision','archived'},{'operation_id','expected_revision','archived'})
        operation, expected = identity(body['operation_id']),revision(body['expected_revision'])
        if type(body['archived']) is not bool:
            raise EditError('invalid','Boolean archived required')
        fingerprint = digest(['archive',project_id,graphic_id,body])
        self.authorize_in_work(work,actor,project_id,'edit')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id)
        self._cas(asset,expected)
        if asset['purged']:
            raise EditError('gone','A purged graphic cannot be restored')
        changed = asset['archived']!=body['archived']
        if changed:
            work.graphics.update(graphic_id,{'archived':int(body['archived'])})
            work.graphics.activity(actor.user_id,project_id,graphic_id,'archived' if body['archived'] else 'restored',{'archived':body['archived']})
        result = dict(success=True,operation_id=operation,graphic=self._graphic(work,project_id,graphic_id,self._default_locale(work,project_id),actor))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id if changed else None)
        return result

    def archive(self, actor, project_id, graphic_id, body):
        with self.work(write=True) as work:
            result = self.archive_in_work(work, actor, project_id, graphic_id, body)
            work.commit()
            return result

    def purge_in_work(self, work, actor, project_id, graphic_id, body):
        fields(body,{'operation_id','expected_revision','confirm'},{'operation_id','expected_revision','confirm'})
        operation, expected = identity(body['operation_id']),revision(body['expected_revision'])
        if body['confirm'] is not True:
            raise EditError('confirmation','Confirm permanent removal of graphic image bytes')
        fingerprint = digest(['purge',project_id,graphic_id,body])
        self.authorize_in_work(work,actor,project_id,'purge')
        receipt = work.graphics.receipt(actor.user_id,operation,fingerprint)
        if receipt:
            return receipt
        asset = self._asset(work,project_id,graphic_id)
        self._cas(asset,expected)
        if not asset['archived'] or asset['purged']:
            raise EditError('state','Archive this graphic before purging its image bytes')
        blob_ids = [row[0] for row in work.connection.execute('SELECT DISTINCT blob_id FROM project_graphic_versions WHERE graphic_id=? AND blob_id IS NOT NULL',(graphic_id,))]
        work.connection.execute('UPDATE project_graphic_versions SET blob_id=NULL WHERE graphic_id=?',(graphic_id,))
        for blob_id in blob_ids:
            work.connection.execute('DELETE FROM project_graphic_blobs WHERE id=? AND NOT EXISTS(SELECT 1 FROM project_graphic_versions WHERE blob_id=?)',(blob_id,blob_id))
        work.graphics.invalidate_capacity()
        work.graphics.update(graphic_id,{'purged':1})
        work.graphics.activity(actor.user_id,project_id,graphic_id,'bytes_purged',{'version_count':asset['version_count']})
        result = dict(success=True,operation_id=operation,graphic=self._graphic(work,project_id,graphic_id,self._default_locale(work,project_id),actor))
        self._finish(work,actor,project_id,operation,fingerprint,result,graphic_id)
        return result

    def purge(self, actor, project_id, graphic_id, body):
        with self.work(write=True) as work:
            result = self.purge_in_work(work, actor, project_id, graphic_id, body)
            work.commit()
            return result

    def activity(self, actor, project_id, graphic_id, query=None):
        parsed = page_query(query or {})
        with self.work() as work:
            self.authorize_in_work(work,actor,project_id)
            self._asset(work,project_id,graphic_id)
            rows,total = work.graphics.child_page('project_graphic_activity',project_id,graphic_id,parsed,
                include_tasks=module_allowed(work.connection, actor.user_id, project_id, 'tasks'))
            for row in rows:
                row['changes'] = json.loads(row['changes'])
                row['username'] = work.graphics.author_name('project_graphic_activity',row['id'],'user_id',row['user_id'])
            return dict(success=True,activity=rows,total=total,**parsed)

    def export(self, actor, project_id, body):
        from .graphic_delivery import export
        return export(self,actor,project_id,body)
