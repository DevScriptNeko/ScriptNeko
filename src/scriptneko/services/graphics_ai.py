"""Curated asset facts and explicitly selected immutable image evidence for AI."""
from base64 import b64encode,b64decode
from copy import deepcopy

from scriptneko.domain.ai_assistant import bounded,identity,fields
from scriptneko.sdk import ProviderImage
from scriptneko.services.edits import Actor,EditError


def clipped(value,maximum):
    text=value if isinstance(value,str) else ''
    return text[:maximum],len(text)>maximum


def graphic_fact(value,locale=None):
    result={key:deepcopy(value.get(key)) for key in ('id','revision','category','current_source_version_id','status',
        'assigned_to','created_by','created_at','updated_at','open_task_count')}
    for key in ('assignee_username','creator_username'):
        result[key]=clipped(value.get(key),100)[0] or None
    for key,limit in (('name',300),('game_path',400),('description',2000),('source_text',16000)):
        result[key],result[key+'_truncated']=clipped(value.get(key),limit)
    result['tags']=[{key:tag.get(key) for key in ('id','name','color')} for tag in value.get('tags',[])[:20]]
    localized=value.get('localization')
    if isinstance(localized,dict):
        result['localization']={key:localized.get(key) for key in ('locale','revision','status','current_version_id','approved_version_id',
            'current_review_state','current_review_revision','stale')}
        for key in ('target_text','notes'):
            result['localization'][key],result['localization'][key+'_truncated']=clipped(localized.get(key),16000 if key=='target_text' else 2000)
    else:
        result['localization']=dict(locale=locale,revision=0,target_text='',notes='',status='not_started',stale=False,
            current_version_id=None,approved_version_id=None,current_review_state=None,current_review_revision=None) if locale else None
    return result


def version_fact(row):
    result={key:row.get(key) for key in ('id','graphic_id','kind','locale','number','filename','mime','size','sha256','width','height','source_version_id','review_state','review_revision','stale','created_by','created_at')}
    result['creator_username']=clipped(row.get('creator_username'),100)[0] or None
    return result


class GraphicsAI:
    def __init__(self,graphics,prepare_image,*,actions=None,image_edits=None):
        from .graphic_actions import GraphicsActions
        self.graphics,self.prepare_image=graphics,prepare_image
        self.actions=actions if actions is not None else GraphicsActions(graphics,image_edits=image_edits)
        self.image_edits=image_edits if image_edits is not None else self.actions.image_edits

    @property
    def names(self):
        return ('list_graphics','graphic_details','graphic_tag_catalog') + (('graphic_upload_details',) if self.actions.uploads else ()) + (
            ('graphic_image_edit_configuration','list_graphic_image_edits','get_graphic_image_edit') if self.image_edits else ())

    def available(self,uid,pid):
        try:
            self.graphics.authorize(Actor(uid),pid)
            return True
        except EditError:
            return False

    def read(self,uid,pid,item):
        actor=Actor(uid)
        self.graphics.authorize(actor,pid)
        if item['name']=='list_graphics':
            query={key:str(item[key]) for key in ('q','status','locale','limit') if key in item}
            query.setdefault('limit','10')
            page=self.graphics.page(actor,pid,query=query)
            graphics=[]
            for row in page['graphics']:
                fact=graphic_fact(row,page['locale'])
                snapshot=self.actions.snapshot(actor,pid,row['id'],page['locale'])
                if snapshot['graphic_revision']!=fact['revision'] or snapshot['current_source_version_id']!=fact['current_source_version_id']:
                    raise EditError('conflict','Graphic changed while its assistant evidence was captured')
                fact['_snapshot']=snapshot;graphics.append(fact)
            result=dict(kind=item['name'],graphics=graphics,total=page['total'],truncated=page['total']>len(page['graphics']),
                members=[{key:member[key] for key in ('id','username')} for member in page.get('members',[])[:50]])
        elif item['name']=='graphic_details':
            result=self.details(actor,pid,item['graphic_id'],item.get('locale'),item.get('comments_offset',0),item.get('versions_offset',0))
        elif item['name']=='graphic_upload_details' and self.actions.uploads:
            result=dict(kind=item['name'],upload=self.actions.uploads.status(actor,pid,item['upload_id']))
        elif item['name']=='graphic_tag_catalog':
            query={key:str(item[key]) for key in ('q','limit','offset') if key in item};query.setdefault('limit','10')
            page=self.graphics.tags(actor,pid,query=query)
            result=dict(kind=item['name'],tags=deepcopy(page['tags']),total=page['total'])
        elif item['name']=='graphic_image_edit_configuration' and self.image_edits:
            configured=self.image_edits.configuration(uid,pid)
            result=dict(kind=item['name'],providers=deepcopy(configured['providers']))
        elif item['name']=='list_graphic_image_edits' and self.image_edits:
            page=self.image_edits.page(uid,pid,limit=item.get('limit',10),offset=item.get('offset',0))
            result=dict(kind=item['name'],jobs=deepcopy(page['jobs']),total=page['total'])
        elif item['name']=='get_graphic_image_edit' and self.image_edits:
            result=dict(kind=item['name'],job=deepcopy(self.image_edits.read(uid,pid,item['job_id'])['job']))
        else:
            raise EditError('unavailable','This graphics read tool is unavailable')
        bounded(result)
        self.graphics.authorize(actor,pid)
        return result

    def details(self,actor,pid,gid,locale=None,comments_offset=0,versions_offset=0,*,capture_snapshot=True):
        detail=self.graphics.read(actor,pid,gid,locale)
        snapshot=None
        if capture_snapshot:
            snapshot=self.actions.snapshot(actor,pid,gid,detail['locale'])
            if snapshot['graphic_revision']!=detail['graphic']['revision'] or snapshot['current_source_version_id']!=detail['graphic']['current_source_version_id']:
                raise EditError('conflict','Graphic changed while capturing its assistant reference')
        comments=self.graphics.comments(actor,pid,gid,query={'limit':'10','offset':str(comments_offset)})
        versions=self.graphics.versions(actor,pid,gid,query={'limit':'10','offset':str(versions_offset)})
        entries=[]
        for row in comments['comments']:
            item={key:row.get(key) for key in ('id','revision','version_id','created_at','author','username','user_id')}
            item['body'],item['body_truncated']=clipped(row.get('body'),2000)
            entries.append(item)
        result=dict(kind='graphic_details',graphic=graphic_fact(detail['graphic'],detail['locale']),
                    members=[{key:member[key] for key in ('id','username')} for member in detail.get('members',[])[:50]],
                    versions=[version_fact(row) for row in versions['versions']],comments=entries,
                    comments_total=comments['total'],versions_total=versions['total'],
                    comments_offset=comments_offset,versions_offset=versions_offset,
                    comments_next_offset=comments_offset+len(entries) if comments_offset+len(entries)<comments['total'] else None,
                    versions_next_offset=versions_offset+len(versions['versions']) if versions_offset+len(versions['versions'])<versions['total'] else None)
        if snapshot is not None:
            result['graphic']['_snapshot']=snapshot
        bounded(result)
        return result

    @staticmethod
    def command(body):
        fields(body,{'operation_id','action_indexes','confirm'},{'confirm_cost'})
        identity(body['operation_id'])
        indexes=body['action_indexes']
        if body['confirm'] is not True:
            raise EditError('confirmation','Confirm the displayed graphics actions')
        if ('confirm_cost' in body and type(body['confirm_cost']) is not bool
                or type(indexes) is not list or not 1<=len(indexes)<=10
                or any(type(index) is not int or not 0<=index<10 for index in indexes) or len(set(indexes))!=len(indexes)):
            raise EditError('invalid','Select one to ten unique graphic action indexes')
        return indexes

    def replay(self,work,uid,pid,turn_id,body):
        from scriptneko.domain.ai_assistant import digest
        fingerprint=digest(['graphics_actions',pid,turn_id,body])
        receipt=work.assistant.operation(uid,body['operation_id'])
        if receipt:
            if receipt['fingerprint']!=fingerprint:
                raise EditError('operation_conflict','Assistant operation was reused for a different graphics bundle')
            for action in receipt['result']['actions']:
                self.actions.authorize_in_work(work,Actor(uid),pid,action)
            return fingerprint,deepcopy(receipt['result'])
        return fingerprint,None

    def selected(self,work,uid,pid,turn_id,body):
        from scriptneko.services.ai_assistant import AiAssistant
        from scriptneko.domain.ai_assistant_graphics import validate_actions
        row=work.assistant.turn(uid,pid,turn_id)
        if not row or row['state']!='completed':
            raise EditError('state','Only your completed graphics actions can be applied')
        indexes=body['action_indexes'];suggestions=row['graphics_actions']
        prior=(row['review_result'] or {}).get('graphics_actions',{})
        if (any(index>=len(suggestions) for index in indexes)
                or set(indexes)&set(prior.get('action_indexes',[])) or set(indexes)&set(prior.get('retired_indexes',[]))):
            raise EditError('state','An action is missing, already applied or needs a fresh review')
        evidence=AiAssistant.graphics_evidence(row['facts'])
        validate_actions([suggestions[index] for index in indexes],evidence,row['facts'])
        actions=[{key:suggestions[index][key] for key in ('name','arguments')} for index in indexes]
        gids={action['arguments'].get('graphic_id') for action in actions}
        snapshots=[value['_snapshot'] for value in evidence if value['id'] in gids or any(action['name']=='create_graphic_tag' for action in actions)]
        for action in actions:
            self.actions.authorize_in_work(work,Actor(uid),pid,action)
        if any(action['name']=='request_graphic_image_edit' for action in actions) and body.get('confirm_cost') is not True:
            raise EditError('confirmation','Approve image editing provider costs before queuing the selected image actions')
        return row,actions,snapshots,prior

    def prepare_actions(self,assistant,uid,pid,turn_id,body):
        self.command(body);identity(turn_id)
        with assistant.work() as work:
            assistant.enabled_in_work(work,uid,pid)
            _,receipt=self.replay(work,uid,pid,turn_id,body)
            if receipt is not None:
                return None
            _,actions,_,_=self.selected(work,uid,pid,turn_id,body)
        # Image verification/provider-plan preparation is outside the metadata
        # writer. These methods perform no provider inference or paid network.
        return self.actions.prepare_batch(Actor(uid),pid,actions,body['operation_id'],confirm_cost=body.get('confirm_cost') is True)

    def apply_in_work(self,work,uid,pid,turn_id,body,*,prepared=None):
        self.command(body);identity(turn_id)
        fingerprint,receipt=self.replay(work,uid,pid,turn_id,body)
        if receipt is not None:
            return receipt
        if work.assistant.capacity(uid)['operation_count']>=20000:
            raise EditError('budget','Assistant operation capacity reached')
        row,actions,snapshots,prior=self.selected(work,uid,pid,turn_id,body)
        batch=self.actions.apply_batch_in_work(work,Actor(uid),pid,actions,body['operation_id'],
            snapshots=snapshots,prepared_by_index=prepared)
        result=dict(success=True,kind='graphics_actions',turn_id=turn_id,operation_id=body['operation_id'],
            action_indexes=list(body['action_indexes']),actions=actions,results=batch['results'])
        work.assistant.record(uid,body['operation_id'],fingerprint,result)
        reviewed=deepcopy(row['review_result'] or {})
        cumulative={item['action_index']:item for item in prior.get('results',[])}
        cumulative.update({index:dict(action_index=index,result=value) for index,value in zip(body['action_indexes'],batch['results'])})
        reviewed['graphics_actions']=dict(action_indexes=sorted(set(prior.get('action_indexes',[]))|set(body['action_indexes'])),results=list(cumulative.values()))
        work.assistant.update(turn_id,dict(review_result=reviewed))
        return result

    @staticmethod
    def job_command(turn_id,job_id,body):
        identity(turn_id);identity(job_id)
        fields(body,{'operation_id','confirm'})
        identity(body['operation_id'])
        if body['confirm'] is not True:
            raise EditError('confirmation','Approve the displayed generated image before publishing a version')

    def job_replay(self,work,uid,pid,turn_id,job_id,body):
        from scriptneko.domain.ai_assistant import digest
        fingerprint=digest(['graphic_image_edit',pid,turn_id,job_id,body])
        receipt=work.assistant.operation(uid,body['operation_id'])
        if receipt is None:
            return fingerprint,None
        if receipt['fingerprint']!=fingerprint:
            raise EditError('operation_conflict','Assistant image approval operation was reused')
        # Replays remain subject to current graphics authority and private job
        # access, including after the owner clears the conversation.
        self.actions.authorize_in_work(work,Actor(uid),pid,receipt['result']['action'])
        self.image_edits.row_in_work(work,Actor(uid),pid,job_id,write=True)
        return fingerprint,deepcopy(receipt['result'])

    def selected_job(self,work,uid,pid,turn_id,job_id):
        if self.image_edits is None:
            raise EditError('unavailable','Image editing is unavailable')
        row=work.assistant.turn(uid,pid,turn_id)
        if row is None or row['state']!='completed':
            raise EditError('not_found','Your completed assistant turn was not found')
        known={}
        for value in row['facts'].values():
            if type(value) is not dict:
                continue
            candidates=[value['job']] if type(value.get('job')) is dict else value.get('jobs',[])
            for job in candidates:
                known[job['id']]=job['graphic_id']
        for value in (row['review_result'] or {}).get('graphics_actions',{}).get('results',[]):
            job=value.get('result',{}).get('job')
            if type(job) is dict:
                known[job['id']]=job['graphic_id']
        if job_id not in known:
            raise EditError('not_found','Image editing job is not part of this private turn')
        job=self.image_edits.row_in_work(work,Actor(uid),pid,job_id,write=True)
        if job['graphic_id']!=known[job_id]:
            raise EditError('conflict','Image editing identity changed')
        action=dict(name='apply_graphic_image_edit',arguments=dict(graphic_id=job['graphic_id'],job_id=job_id,confirm=True))
        self.actions.authorize_in_work(work,Actor(uid),pid,action)
        return row,action

    def prepare_job_apply(self,assistant,uid,pid,turn_id,job_id,body):
        self.job_command(turn_id,job_id,body)
        with assistant.work() as work:
            assistant.enabled_in_work(work,uid,pid)
            _,receipt=self.job_replay(work,uid,pid,turn_id,job_id,body)
            if receipt is not None:
                return None
            _,action=self.selected_job(work,uid,pid,turn_id,job_id)
        return self.actions.prepare(Actor(uid),pid,action,body['operation_id'])

    def apply_job_in_work(self,work,uid,pid,turn_id,job_id,body,*,prepared=None):
        self.job_command(turn_id,job_id,body)
        fingerprint,receipt=self.job_replay(work,uid,pid,turn_id,job_id,body)
        if receipt is not None:
            return receipt
        if work.assistant.capacity(uid)['operation_count']>=20000:
            raise EditError('budget','Assistant operation capacity reached')
        row,action=self.selected_job(work,uid,pid,turn_id,job_id)
        result=self.actions.apply_in_work(work,Actor(uid),pid,action,body['operation_id'],prepared=prepared)
        receipt=dict(success=True,kind='graphic_image_edit',operation_id=body['operation_id'],turn_id=turn_id,
            job_id=job_id,action=action,result=result)
        work.assistant.record(uid,body['operation_id'],fingerprint,receipt)
        reviewed=deepcopy(row['review_result'] or {})
        reviewed.setdefault('image_edits',{})[job_id]=dict(version_id=result['version_id'],operation_id=body['operation_id'])
        work.assistant.update(turn_id,dict(review_result=reviewed))
        return receipt

    def prepare(self,uid,pid,selection,*,capture_snapshot=True):
        fields(selection,{'graphic_id','version_id'})
        gid,vid=(identity(selection[key]) for key in ('graphic_id','version_id'))
        actor=Actor(uid)
        detail=self.graphics.read(actor,pid,gid)
        raw,mime,digest=self.graphics.image(actor,pid,gid,vid,representation='download')
        image=self.prepare_image(raw)
        # Image parsing can be slow; only the exact source snapshot admitted
        # above can reach the caller. No rebase to the latest asset revision.
        current=self.graphics.read(actor,pid,gid)
        if current['graphic']['revision']!=detail['graphic']['revision']:
            raise EditError('conflict','Graphic changed while preparing image evidence')
        saved=dict(graphic_id=gid,version_id=vid,graphic_revision=detail['graphic']['revision'],
                   original_sha256=digest,mime=image.mime,width=image.width,height=image.height,
                   sha256=image.sha256,data=b64encode(image.data).decode('ascii'))
        facts=self.details(actor,pid,gid,capture_snapshot=capture_snapshot)
        facts['image_evidence']={key:saved[key] for key in saved if key!='data'}
        facts['image_evidence']['resized_preview']=True
        return saved,facts

    def check(self,uid,pid,saved):
        identity(saved['graphic_id']);identity(saved['version_id'])
        value=self.graphics.read(Actor(uid),pid,saved['graphic_id'])
        if value['graphic']['revision']!=saved['graphic_revision']:
            raise EditError('conflict','Graphic changed since image evidence was selected')

    @staticmethod
    def image(saved):
        try:
            return ProviderImage(b64decode(saved['data'],validate=True),saved['mime'],saved['width'],saved['height'],saved['sha256'])
        except (TypeError,ValueError,KeyError):
            raise EditError('invalid','Invalid private image evidence') from None
