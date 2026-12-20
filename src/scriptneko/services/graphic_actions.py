"""One canonical graphics executor for MCP, approved chat and autonomous teams.

Methods ending in ``in_work`` never open/commit a transaction. A caller can
atomically apply a bundle and its own operation receipt on the same connection.
"""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from time import time
from types import MappingProxyType
from uuid import NAMESPACE_URL, uuid5

from scriptneko.domain.graphic_actions import UPLOAD_ACTIONS, validate
from scriptneko.domain.project_graphics import digest, identity, locale
from scriptneko.services.edits import EditError


@dataclass(frozen=True)
class PreparedGraphicImageEdit:
    job_id: str
    graphic_id: str
    actor_id: int
    project_id: str
    image: object


@dataclass(frozen=True)
class PreparedGraphicImageEditRequest:
    graphic_id: str
    actor_id: int
    project_id: str
    operation_id: str
    prepared: object


class GraphicsActions:
    def __init__(self,graphics,uploads=None,image_edits=None):
        self.graphics,self.uploads,self.image_edits=graphics,uploads,image_edits

    @staticmethod
    def validate(action):
        return validate(action)

    def authorize_in_work(self,work,actor,pid,action):
        action=validate(action);name=action['name'];args=action['arguments']
        permission=('purge' if name=='purge_graphic' else 'review' if (name=='review_graphic_version' and args['state']!='in_review'
                    or name=='update_graphic_text' and args.get('status')=='approved')
                    else 'comment' if name in ('add_graphic_comment','edit_graphic_comment','create_graphic_task','link_graphic_task') else 'edit')
        self.graphics.authorize_in_work(work,actor,pid,permission)
        if name in ('create_graphic_task', 'link_graphic_task'):
            work.tasks.authorize(actor, pid)
        if name in ('request_graphic_image_edit','apply_graphic_image_edit'):
            if self.image_edits is None:
                raise EditError('unavailable','Graphic image editing is unavailable')
            if name=='request_graphic_image_edit':
                self.image_edits.authorize_in_work(work,actor,pid,write=True,paid=True)
            else:
                job=self.image_edits.row_in_work(work,actor,pid,args['job_id'],write=True)
                if job['graphic_id']!=args['graphic_id']:
                    raise EditError('invalid','Image editing job belongs to another graphic')
        if 'graphic_id' in args:
            self.graphics._asset(work,pid,args['graphic_id'])
        if name=='edit_graphic_comment':
            row=work.graphics.comment(pid,args['graphic_id'],args['comment_id'])
            policy=self.graphics.authorize_in_work(work,actor,pid,'comment')
            if row['user_id']!=actor.user_id and not policy['can_purge']:
                raise EditError('forbidden','Only the author or administrator can edit a graphic comment')

    def prepare(self,actor,pid,action,operation_id=None,*,confirm_cost=False):
        action=validate(action)
        if action['name'] in UPLOAD_ACTIONS:
            if self.uploads is None:
                raise EditError('unavailable','Private graphic uploads are unavailable')
            return self.uploads.prepare(actor,pid,action['arguments']['upload_id'])
        if action['name']=='apply_graphic_image_edit':
            if self.image_edits is None:
                raise EditError('unavailable','Graphic image editing is unavailable')
            args=action['arguments']
            job=self.image_edits.read(actor.user_id,pid,args['job_id'])['job']
            if job['graphic_id']!=args['graphic_id']:
                raise EditError('invalid','Image editing job belongs to another graphic')
            image=self.image_edits.prepare_apply(actor.user_id,pid,args['job_id'])
            if image is None:
                raise EditError('state','This image edit was already applied; retry the exact original operation')
            return PreparedGraphicImageEdit(args['job_id'],args['graphic_id'],actor.user_id,pid,MappingProxyType(deepcopy(image)))
        if action['name']=='request_graphic_image_edit':
            if self.image_edits is None:
                raise EditError('unavailable','Graphic image editing is unavailable')
            if confirm_cost is not True or operation_id is None:
                raise EditError('confirmation','Explicit host approval is required before reserving a paid image edit')
            operation_id=identity(operation_id)
            body=action['arguments']|dict(operation_id=operation_id,confirm_cost=True)
            prepared=self.image_edits.prepare_start(actor.user_id,pid,body)
            return PreparedGraphicImageEditRequest(body['graphic_id'],actor.user_id,pid,operation_id,prepared)
        return None

    def prepare_batch(self,actor,pid,actions,operation_id,*,confirm_cost=False):
        identity(pid);identity(operation_id)
        if type(actions) is not list or not 1<=len(actions)<=20:
            raise EditError('invalid','Supply a bounded graphics action bundle')
        result={}
        for index,action in enumerate(actions):
            child=uuid5(NAMESPACE_URL,f'graphic-actions:{actor.user_id}:{pid}:{operation_id}:{index}').hex
            prepared=self.prepare(actor,pid,action,child,confirm_cost=confirm_cost)
            if prepared is not None:
                result[index]=prepared
        return result

    @staticmethod
    def _receipt(work,actor,operation,fingerprint):
        row=work.connection.execute('SELECT project_id,fingerprint,result FROM graphic_ai_action_receipts WHERE actor_id=? AND operation_id=?',
            (actor.user_id,operation)).fetchone()
        if row:
            if row['fingerprint']!=fingerprint:
                raise EditError('operation_conflict','Graphics action operation identity was reused')
            return work.graphics.scoped_result(actor.user_id, row['project_id'], json.loads(row['result']))
        return None

    @staticmethod
    def _record(work,actor,pid,operation,fingerprint,result):
        if work.connection.execute('SELECT count(*) FROM graphic_ai_action_receipts WHERE actor_id=?',(actor.user_id,)).fetchone()[0]>=20000:
            raise EditError('too_large','Graphics AI action receipt capacity is reached')
        encoded=json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        if len(encoded.encode('utf8'))>512*1024:
            raise EditError('too_large','Graphics action receipt exceeds its bound')
        work.connection.execute('INSERT INTO graphic_ai_action_receipts(actor_id,project_id,operation_id,fingerprint,result,created_at) VALUES (?,?,?,?,?,?)',
            (actor.user_id,pid,operation,fingerprint,encoded,time()))

    def replay(self,actor,pid,action,operation_id):
        """Authorize a durable receipt before any expiring upload preparation."""
        action=validate(action);identity(pid);identity(operation_id)
        with self.graphics.work(write=True) as work:
            self.authorize_in_work(work,actor,pid,action)
            result=self._receipt(work,actor,operation_id,digest(['graphic_action',pid,action]))
            work.commit()
            return result

    def apply_in_work(self,work,actor,pid,action,operation_id,*,prepared=None):
        pid=identity(pid);operation_id=identity(operation_id);action=validate(action)
        self.authorize_in_work(work,actor,pid,action)
        fingerprint=digest(['graphic_action',pid,action])
        replay=self._receipt(work,actor,operation_id,fingerprint)
        if replay is not None:
            return replay
        name=action['name'];args=deepcopy(action['arguments']);gid=args.pop('graphic_id',None)
        args['operation_id']=operation_id
        if name=='update_graphic_metadata':
            changes=args.pop('changes');result=self.graphics.update_in_work(work,actor,pid,gid,args|changes)
        elif name=='update_graphic_text':
            selected_locale=args.pop('locale');result=self.graphics.localization_in_work(work,actor,pid,gid,selected_locale,args)
        elif name=='add_graphic_comment':
            result=self.graphics.add_comment_in_work(work,actor,pid,gid,args)
        elif name=='edit_graphic_comment':
            comment_id=args.pop('comment_id');result=self.graphics.edit_comment_in_work(work,actor,pid,gid,comment_id,args)
        elif name in ('create_graphic_task','link_graphic_task'):
            result=self.graphics.task_in_work(work,actor,pid,gid,args)
        elif name=='create_graphic_tag':
            result=self.graphics.create_tag_in_work(work,actor,pid,args)
        elif name=='assign_graphic_tags':
            result=self.graphics.assign_tags_in_work(work,actor,pid,gid,args)
        elif name=='review_graphic_version':
            version_id=args.pop('version_id');result=self.graphics.review_in_work(work,actor,pid,gid,version_id,args)
        elif name=='archive_graphic':
            result=self.graphics.archive_in_work(work,actor,pid,gid,args)
        elif name=='purge_graphic':
            result=self.graphics.purge_in_work(work,actor,pid,gid,args)
        elif name in UPLOAD_ACTIONS:
            if self.uploads is None or prepared is None or args.pop('upload_id')!=prepared.upload_id:
                raise EditError('invalid','Prepare this exact private graphic upload before opening a writer')
            if prepared.actor_id!=actor.user_id or prepared.project_id!=pid or prepared.content is None:
                raise EditError('forbidden','Verified graphic upload is unavailable to this actor/project')
            if name=='import_graphic':
                result=self.graphics.import_asset_prepared_in_work(work,actor,pid,args,prepared.image())
            else:
                result=self.graphics.upload_version_prepared_in_work(work,actor,pid,gid,args,prepared.image())
            self.uploads.consume_in_work(work,actor,pid,prepared,operation_id)
        elif name=='apply_graphic_image_edit':
            job_id=args.pop('job_id')
            if (self.image_edits is None or not isinstance(prepared,PreparedGraphicImageEdit)
                    or (prepared.job_id,prepared.graphic_id,prepared.actor_id,prepared.project_id)!=(job_id,gid,actor.user_id,pid)):
                raise EditError('invalid','Prepare this exact image edit before opening a writer')
            result=self.image_edits.apply_in_work(work,actor,pid,job_id,args,prepared=dict(prepared.image))
        elif name=='request_graphic_image_edit':
            if (self.image_edits is None or not isinstance(prepared,PreparedGraphicImageEditRequest)
                    or (prepared.graphic_id,prepared.actor_id,prepared.project_id,prepared.operation_id)!=(gid,actor.user_id,pid,operation_id)):
                raise EditError('confirmation','Prepare and explicitly approve this exact paid image editing request')
            result=self.image_edits.start_in_work(work,actor,pid,args|dict(graphic_id=gid,confirm_cost=True),prepared=prepared.prepared)
        else:
            raise EditError('invalid','Unsupported graphics action')
        self._record(work,actor,pid,operation_id,fingerprint,result)
        return result

    def apply(self,actor,pid,action,operation_id,*,confirm_cost=False):
        replay=self.replay(actor,pid,action,operation_id)
        if replay is not None:
            return replay
        prepared=self.prepare(actor,pid,action,operation_id,confirm_cost=confirm_cost)
        with self.graphics.work(write=True) as work:
            result=self.apply_in_work(work,actor,pid,action,operation_id,prepared=prepared)
            # Commit even a replay: guarded MCP work rechecks OAuth and deadline.
            work.commit()
            return result

    def snapshot_in_work(self,work,actor,pid,gid,selected_locale=None):
        self.graphics.authorize_in_work(work,actor,pid)
        selected_locale=locale(selected_locale) if selected_locale else self.graphics._default_locale(work,pid)
        asset=self.graphics._graphic(work,pid,gid,selected_locale,actor)
        localized=asset['localization'] or dict(locale=selected_locale,revision=0,target_text='',notes='',status='not_started',current_version_id=None,approved_version_id=None)
        rows,_=work.graphics.child_page('project_graphic_versions',pid,gid,dict(limit=100,offset=0))
        def row_digest(sql,parameters):
            hash_value=sha256()
            for row in work.connection.execute(sql,parameters):
                hash_value.update(json.dumps(tuple(row),ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf8'))
                hash_value.update(b'\n')
            return hash_value.hexdigest()
        comment_rows=work.connection.execute('SELECT id,revision,version_id,body,user_id FROM project_graphic_comments WHERE project_id=? AND graphic_id=? ORDER BY created_at DESC,id DESC LIMIT 10',(pid,gid)).fetchall()
        links=work.connection.execute('''SELECT l.id,l.task_id,l.version_id,l.comment_id,t.revision FROM task_graphic_links l
            JOIN translator_tasks t ON t.project_id=l.project_id AND t.id=l.task_id WHERE l.project_id=? AND l.graphic_id=? ORDER BY l.id''',(pid,gid)).fetchall()
        from scriptneko.domain.module_access import module_allowed
        if not module_allowed(work.connection, actor.user_id, pid, 'tasks'):
            links = []
        catalog=work.connection.execute('SELECT id,name,color,revision FROM project_graphic_tags WHERE project_id=? ORDER BY name_key,id LIMIT 50',(pid,)).fetchall()
        result=dict(graphic_id=gid,locale=selected_locale,graphic_revision=asset['revision'],tag_revision=asset['tag_revision'],
            current_source_version_id=asset['current_source_version_id'],source_sha256=asset['source']['sha256'] if asset['source'] else None,
            metadata={key:deepcopy(asset[key]) for key in ('name','game_path','description','category','source_text','assigned_to','archived','purged')},
            localization={key:deepcopy(localized[key]) for key in ('locale','revision','target_text','notes','status','current_version_id','approved_version_id')},
            tags=[{key:tag[key] for key in ('id','name','color')} for tag in asset['tags']],
            comments=[dict(row)|dict(body=row['body'][:2000],body_truncated=len(row['body'])>2000) for row in comment_rows],
            comments_total=asset['comment_count'],comments_digest=row_digest('SELECT id,revision FROM project_graphic_comments WHERE project_id=? AND graphic_id=? ORDER BY id',(pid,gid)),
            task_links=[dict(row) for row in links],
            tag_catalog=[dict(row) for row in catalog],tag_catalog_total=work.connection.execute('SELECT count(*) FROM project_graphic_tags WHERE project_id=?',(pid,)).fetchone()[0],
            tag_catalog_digest=row_digest('SELECT id,revision FROM project_graphic_tags WHERE project_id=? ORDER BY id',(pid,)),
            versions=[{key:row[key] for key in ('id','sha256','kind','locale','source_version_id','review_state','review_revision')}|dict(purged=row['blob_id'] is None) for row in rows])
        result['digest']=digest(result)
        return result

    def snapshot(self,actor,pid,gid,selected_locale=None):
        with self.graphics.work() as work:
            return self.snapshot_in_work(work,actor,pid,gid,selected_locale)

    def check_snapshot_in_work(self,work,actor,pid,snapshot):
        if type(snapshot) is not dict or type(snapshot.get('digest')) is not str:
            raise EditError('invalid','A frozen graphics snapshot is required')
        current=self.snapshot_in_work(work,actor,pid,snapshot.get('graphic_id'),snapshot.get('locale'))
        if current!=snapshot:
            raise EditError('conflict','Graphic evidence changed since the AI proposal was prepared')
        return current

    def _clocks(self,work,pid,action):
        name=action['name'];args=action['arguments'];gid=args.get('graphic_id')
        if not gid:
            return {}
        asset=self.graphics._asset(work,pid,gid)
        clocks={}
        if name in ('update_graphic_metadata','upload_graphic_version','archive_graphic','purge_graphic'):
            clocks['expected_revision']=asset['revision']
        elif name=='assign_graphic_tags':
            clocks['expected_revision']=asset['tag_revision']
        elif name=='update_graphic_text':
            localized=work.graphics.localization(pid,gid,args['locale'])
            clocks.update(expected_revision=localized['revision'] if localized else 0,
                          expected_graphic_revision=asset['revision'],expected_source_version_id=asset['current_source_version_id'])
            if 'status' in args:
                current_id=localized['current_version_id'] if localized else None
                current=work.graphics.version(pid,gid,current_id) if current_id else None
                clocks.update(expected_version_id=current_id,
                              expected_review_revision=current['review_revision'] if current else None)
        elif name=='review_graphic_version':
            version=work.graphics.version(pid,gid,args['version_id'])
            clocks.update(expected_revision=version['review_revision'],expected_source_version_id=asset['current_source_version_id'])
        elif name=='edit_graphic_comment':
            clocks['expected_revision']=work.graphics.comment(pid,gid,args['comment_id'])['revision']
        elif name=='request_graphic_image_edit':
            clocks.update(expected_graphic_revision=asset['revision'],expected_source_version_id=asset['current_source_version_id'])
        return clocks

    def apply_batch_in_work(self,work,actor,pid,actions,operation_id,*,snapshots,prepared_by_index=None):
        identity(pid);identity(operation_id)
        if type(actions) is not list or not 1<=len(actions)<=20 or type(snapshots) is not list or len(snapshots)>20:
            raise EditError('invalid','A bounded graphics action bundle and frozen snapshots are required')
        actions=[validate(action) for action in actions]
        fingerprint=digest(['graphic_action_batch',pid,actions,snapshots])
        for action in actions:
            self.authorize_in_work(work,actor,pid,action)
        replay=self._receipt(work,actor,operation_id,fingerprint)
        if replay is not None:
            return replay
        checked={}
        for snapshot in snapshots:
            current=self.check_snapshot_in_work(work,actor,pid,snapshot)
            if current['graphic_id'] in checked:
                raise EditError('invalid','Supply one frozen snapshot per graphic')
            checked[current['graphic_id']]=current
        for action in actions:
            if action['arguments'].get('graphic_id') not in checked and 'graphic_id' in action['arguments']:
                raise EditError('invalid','Each modified graphic needs frozen evidence')
            clocks=self._clocks(work,pid,action)
            if any(action['arguments'][key]!=value for key,value in clocks.items()):
                raise EditError('conflict','Graphic action revisions do not match their frozen evidence')
        results=[None]*len(actions)
        order=sorted(range(len(actions)),key=lambda index:0 if actions[index]['name'] in ('request_graphic_image_edit','apply_graphic_image_edit') else 1)
        for index in order:
            action=actions[index]
            current=deepcopy(action)
            clocks=self._clocks(work,pid,current)
            # Only our preceding commands can change these clocks under the
            # shared writer lock. Original/source identities are never rebased.
            for key,value in clocks.items():
                if key in ('expected_source_version_id','expected_version_id') or action['name']=='request_graphic_image_edit':
                    if value!=current['arguments'][key]:
                        raise EditError('conflict','A preceding action changed the graphic original')
                else:
                    current['arguments'][key]=value
            child=uuid5(NAMESPACE_URL,f'graphic-actions:{actor.user_id}:{pid}:{operation_id}:{index}').hex
            result=self.apply_in_work(work,actor,pid,current,child,prepared=(prepared_by_index or {}).get(index))
            results[index]=result
        for index,action in enumerate(actions):
            if action['name']!='request_graphic_image_edit':
                continue
            prepared=(prepared_by_index or {}).get(index)
            # A prior single-action admission must never be rewritten by a
            # later bundle. Only fresh same-transaction jobs may be sealed.
            if not isinstance(prepared,PreparedGraphicImageEditRequest) or getattr(prepared.prepared,'existing_id',None):
                raise EditError('state','A graphics bundle cannot reseal a previously admitted image edit')
            job_id=results[index]['job']['id']
            self.image_edits.seal_start_in_work(work,actor,pid,job_id)
            job=self.image_edits.public(self.image_edits.row_in_work(work,actor,pid,job_id,write=True))
            results[index]=dict(success=True,job=job)
            child=uuid5(NAMESPACE_URL,f'graphic-actions:{actor.user_id}:{pid}:{operation_id}:{index}').hex
            work.connection.execute('UPDATE graphic_ai_action_receipts SET result=? WHERE actor_id=? AND operation_id=?',
                (json.dumps(results[index],ensure_ascii=False,allow_nan=False,separators=(',',':')),actor.user_id,child))
        result=dict(success=True,operation_id=operation_id,results=results)
        self._record(work,actor,pid,operation_id,fingerprint,result)
        return result
