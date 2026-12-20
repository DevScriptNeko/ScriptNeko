"""Private, bounded assistant turns. Read tools never become write authority."""
from copy import deepcopy
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from scriptneko.domain.ai_assistant import (MAX_CONTEXT, MAX_MESSAGE, MAX_RESPONSE,
    bounded, chat_defaults, decode, digest, fields, identity, period, text)
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectsService, ProjectError
from scriptneko.domain.ai_assistant_limits import (DEFAULT_INSTALLATION_LIMITS,
    account_limits, limits as validate_limits, request_reservation)
from scriptneko.services.ai_assistant_review import guarded_service
from scriptneko.services import ai_scope
from scriptneko.domain.module_access import module_allowed

PUBLIC = ('id','project_id','message','state','answer','proposals','graphics_actions','tag_suggestions',
          'calls_used','tokens_used','usage_known','error_code','review_result','created_at','updated_at')
LEASE_SECONDS = 300


def context_boundary(value, maximum=MAX_CONTEXT):
    try:
        return bounded(value,maximum)
    except EditError as error:
        if error.code=='too_large':
            raise EditError('context_too_large','Assistant project context exceeds its boundary') from None
        raise


class AiAssistant:
    def __init__(self, work_factory, configuration, provider, feature_enabled, *, tags=None,
                 budget_limits=lambda:dict(DEFAULT_INSTALLATION_LIMITS), defaults=lambda:dict(provider='',model=''), read_tools=None, actions=None, graphics=None, clock=time.time):
        self.work, self.configuration, self.provider = work_factory, configuration, provider
        self.feature_enabled, self.tags, self.clock = feature_enabled, tags, clock
        self.budget_limits, self.read_tools, self.actions = budget_limits, read_tools, actions
        self.graphics=graphics
        self.defaults=defaults

    def authorize(self, uid, pid, *, enabled=False):
        if type(uid) is not int or uid < 1:
            raise EditError('sign_in_required', 'An authenticated account is required')
        identity(pid)
        with self.work() as work:
            project = self.policy(work, uid, pid)
        if enabled and self.feature_enabled() is not True:
            raise EditError('disabled', 'AI assistant is disabled in global translation settings')
        return project

    @staticmethod
    def policy(work, uid, pid):
        try:
            project = ProjectsService._project(work.projects, uid, pid)
            from scriptneko.domain.module_access import require_module
            require_module(work.connection, uid, pid, 'ai_chat', metadata=project.metadata)
            user = work.projects.user(uid)
            member = work.projects.ai_chat_member(pid,uid)
            if user['role'] != 'admin' and (member is None or member['allow_ai_chat'] is not True):
                raise ProjectError('forbidden','Administrator or explicitly approved assistant member required')
            return project
        except ProjectError as error:
            raise EditError(error.code, str(error)) from None

    def enabled_in_work(self, work, uid, pid):
        project = self.policy(work, uid, pid)
        if self.feature_enabled() is not True:
            raise EditError('disabled', 'AI assistant is disabled in global translation settings')
        return project

    def configuration_read(self, uid, pid):
        self.authorize(uid, pid)
        with self.work() as work:
            dialogues=module_allowed(work.connection,uid,pid,'dialogues')
        can_apply = False
        if self.actions is not None:
            with self.work() as work:
                self.policy(work,uid,pid)
                try:
                    self.actions.can_edit(work,uid,pid)
                    can_apply = True
                except EditError:
                    pass
        supports_graphics=self.graphics is not None and self.graphics.available(uid,pid)
        can_apply_graphics=False
        graphics_capabilities=dict(can_edit=False,can_review=False,can_comment=False,can_purge=False)
        if supports_graphics:
            graphics_capabilities=self.graphics.graphics.authorize(Actor(uid),pid)
            can_apply_graphics=any(graphics_capabilities.values())
        can_start_image_edits=supports_graphics and self.graphics.image_edits is not None and self.graphics.image_edits.configuration(uid,pid)['can_start']
        return dict(success=True, enabled=self.feature_enabled() is True, can_chat=True,
                    providers=self.provider.describe(), defaults=chat_defaults(self.defaults()), max_calls=2, max_message=MAX_MESSAGE,
                    supports_tags=self.tags is not None and dialogues,
                    supports_apply=self.actions is not None and dialogues,can_apply=can_apply and dialogues,budget=self.budget(uid,pid),
                    supports_graphics=supports_graphics,can_apply_graphics=can_apply_graphics,graphics_capabilities=graphics_capabilities,
                    can_start_image_edits=bool(can_start_image_edits))

    def installation_limits(self):
        return validate_limits(self.budget_limits(),installation=True)

    def model_input(self,uid,pid,provider,model):
        """Pure registered capability lookup; no admission, charge or inference."""
        self.authorize(uid,pid)
        text(provider,100);text(model,200,empty=True)
        plan=self.provider.prepare(provider,model)
        self.authorize(uid,pid)
        return dict(success=True,provider=plan['provider'],model=plan['model'],image_input=deepcopy(plan['image_input']))

    def budget(self, uid, pid):
        with self.work() as work:
            self.policy(work,uid,pid)
            member = work.projects.ai_chat_member(pid,uid)
            installation = self.installation_limits()
            membership = dict(limits=member['ai_chat_limits'],used=work.assistant_limits.totals(self.clock(),uid=uid,pid=pid)) if member else None
            return dict(installation=dict(limits=installation,used=work.assistant_limits.totals(self.clock()),
                                          unreconciled_calls=work.assistant_limits.unreconciled()),
                        account=dict(limits=account_limits(installation),used=work.assistant_limits.totals(self.clock(),uid=uid)),
                        membership=membership,reset_timezone='UTC')

    def public(self, row):
        from scriptneko.domain.ai_assistant_graphics import visible_facts
        result = {key: deepcopy(row[key]) for key in PUBLIC}
        result['provider'] = row['provider_plan']['provider']
        result['model'] = row['provider_plan'].get('model', '')
        result['facts'] = visible_facts(row['facts'])
        result['navigation'] = None
        if row['state'] == 'completed' and row.get('navigation') is not None and self.feature_enabled() is True:
            try:
                with self.work() as work:
                    self.policy(work, row['actor_id'], row['project_id'])
                    ai_scope.require_row(work.connection, row['actor_id'], row['project_id'], row)
                    from .ai_assistant_navigation import resolve
                    result['navigation'] = resolve(work, row, row['navigation'])
            except (EditError, ProjectError):
                # A stale resource may remain readable in private history, but
                # it must no longer be emitted as an executable destination.
                pass
        return result

    def navigation(self, uid, pid, turn_id):
        """Read-only execution preflight, never a client-selected destination."""
        self.authorize(uid, pid, enabled=True)
        identity(turn_id)
        with self.work() as work:
            self.enabled_in_work(work, uid, pid)
            row = work.assistant.turn(uid, pid, turn_id)
            if row is None:
                raise EditError('not_found', 'Private assistant turn not found')
            ai_scope.require_row(work.connection, uid, pid, row)
            if row['state'] != 'completed':
                raise EditError('state', 'Only a completed answer can navigate')
            from .ai_assistant_navigation import resolve
            target = resolve(work, row, row.get('navigation'))
        return dict(success=True, navigation=target)

    def replay_start(self, repository, uid, pid, op, fingerprint):
        saved=repository.operation(uid,op)
        if not saved:
            return None
        if saved['fingerprint']!=fingerprint or saved['result'].get('kind')!='admission':
            raise EditError('operation_conflict','Assistant operation was already used for another command')
        row=repository.turn(uid,pid,saved['result']['turn_id'])
        if not row:
            # Erasing private text never erases the authority tombstone: an old
            # accepted operation can never become a fresh paid request.
            raise EditError('operation_retired','This message was erased; create a new message instead of replaying its operation')
        self.authorize_graphics_row(uid,pid,row)
        with self.work() as work:
            ai_scope.require_row(work.connection,uid,pid,row)
        return dict(success=True,turn=self.public(row))

    def page(self, uid, pid, limit=10, offset=0):
        self.authorize(uid, pid)
        if type(limit) is not int or not 1 <= limit <= 20 or type(offset) is not int or not 0 <= offset <= 1000:
            raise EditError('invalid', 'Invalid assistant pagination')
        with self.work() as work:
            self.policy(work, uid, pid)
            # Private history is capped at 500 turns at admission. Filter before
            # pagination so revoked content does not leave misleading gaps.
            rows, _ = work.assistant.page(uid, pid, 500, 0,
                include_graphics=self.graphics is not None and self.graphics.available(uid,pid))
            rows=[row for row in rows if ai_scope.row_allowed(work.connection,uid,pid,row)]
            total=len(rows)
            rows=rows[offset:offset+limit]
        with self.work() as work:
            self.policy(work,uid,pid)
            for row in rows:
                ai_scope.require_row(work.connection,uid,pid,row)
        return dict(success=True, items=[self.public(row) for row in rows], total=total, limit=limit, offset=offset)

    def read(self, uid, pid, turn_id):
        self.authorize(uid, pid)
        identity(turn_id)
        with self.work() as work:
            self.policy(work, uid, pid)
            row = work.assistant.turn(uid, pid, turn_id)
            if not row:
                raise EditError('not_found', 'Private assistant turn not found')
            self.authorize_graphics_row(uid,pid,row)
            ai_scope.require_row(work.connection,uid,pid,row)
            exchanges = work.assistant.exchanges(turn_id)
        with self.work() as work:
            self.policy(work,uid,pid)
            ai_scope.require_row(work.connection,uid,pid,row)
        # Exchanges are only disclosed to their human owner, never project exports.
        return dict(success=True, turn=self.public(row), exchanges=exchanges)

    def tag_evidence(self, uid, pid, rows):
        if not self.tags:
            return rows
        result = []
        for row in rows:
            saved = self.tags.read(uid, pid, row['document_id'], row['id'])
            result.append({**row, 'tags_revision':saved['revision'], 'tag_ids':[tag['id'] for tag in saved['tags']]})
        return result

    def facts(self, uid, pid, requests, context, interval):
        self.authorize(uid, pid, enabled=True)
        result = {}
        for item in requests:
            name = item['name']
            with self.work() as work:
                self.enabled_in_work(work,uid,pid)
                if not ai_scope.tool_allowed(work.connection,uid,pid,name,context=context):
                    if name not in ai_scope.TOOL_MODULES:
                        raise EditError('response_invalid', 'Assistant requested an unavailable read tool')
                    result[name]=dict(kind=name,unavailable='This module is unavailable for this account or project.',unavailable_code='module_forbidden')
                    continue
            if name == 'glossary':
                result[name] = dict(kind=name, entries=deepcopy(context.get('glossary', [])[:100]))
            elif name == 'tag_catalog' and self.tags:
                result[name] = dict(kind=name, tags=self.tags.catalog(uid, pid, limit=100)['tags'])
            elif name == 'query_tagged_entries' and self.tags:
                value = self.tags.entries(uid, pid, item['tag_id'], limit=item.get('limit', 10))
                result[name] = dict(kind=name, tag=value['tag'], total=value['total'],
                    dialogues=self.tag_evidence(uid, pid, value['entries']))
            elif name == 'weekly_progress' and interval is None:
                result[name] = dict(kind=name, unavailable='A specific UTC period is required; ask the user to use the weekly progress action.')
            elif name in {'recent_dialogues','weekly_progress','project_summary'}:
                with self.work() as work:
                    self.enabled_in_work(work, uid, pid)
                    value = work.assistant.facts(pid, name, interval=interval, limit=item.get('limit', 10))
                if name == 'recent_dialogues':
                    value['dialogues'] = self.tag_evidence(uid, pid, value['dialogues'])
                result[name] = value
            elif self.read_tools is not None and name in self.read_tools.names:
                value = self.read_tools.read(uid,pid,item,interval=interval)
                if value.get('dialogues'):
                    value['dialogues'] = self.tag_evidence(uid,pid,value['dialogues'])
                result[name] = value
            elif self.graphics is not None and name in self.graphics.names:
                result[name]=self.graphics.read(uid,pid,item)
            else:
                raise EditError('response_invalid', 'Assistant requested an unavailable read tool')
        context_boundary(result)
        self.authorize(uid, pid, enabled=True)
        with self.work() as work:
            for name,value in result.items():
                if not value.get('unavailable') and not ai_scope.tool_allowed(work.connection,uid,pid,name,context=context):
                    raise EditError('forbidden','An assistant fact module was revoked during the read')
        return result

    def allowed_tools(self, row, names):
        """Advertise only currently permitted tools inside this turn's ceiling."""
        with self.work() as work:
            self.enabled_in_work(work,row['actor_id'],row['project_id'])
            ai_scope.require_row(work.connection,row['actor_id'],row['project_id'],row)
            return [name for name in names if ai_scope.tool_allowed(work.connection,
                row['actor_id'],row['project_id'],name,context=row['context'])]

    def start(self, uid, pid, body):
        self.authorize(uid, pid, enabled=True)
        fields(body, {'operation_id','message','provider','model','confirm_cost'}, {'period','quick_action','graphic_image','graphic_upload','selected_dialogue'})
        op = identity(body['operation_id'])
        message = text(body['message'], MAX_MESSAGE)
        provider = text(body['provider'], 100)
        model = text(body['model'], 200, empty=True)
        if body['confirm_cost'] is not True:
            raise EditError('confirmation', 'Confirm provider costs before sending this message')
        quick = body.get('quick_action')
        if quick not in (None, 'recent_dialogues', 'weekly_progress'):
            raise EditError('invalid', 'Unknown assistant quick action')
        interval = period(body['period'], self.clock()) if 'period' in body else None
        if quick == 'weekly_progress' and interval is None:
            raise EditError('invalid', 'Weekly progress requires its exact UTC period')
        selected=body.get('selected_dialogue')
        if 'selected_dialogue' in body:
            fields(selected,{'document_id','entry_id'})
            identity(selected['document_id'])
            from scriptneko.domain.ai_assistant_tools import integer
            integer(selected['entry_id'])
        fingerprint = digest([pid, body])
        with self.work() as work:
            self.enabled_in_work(work, uid, pid)
            receipt = self.replay_start(work.assistant,uid,pid,op,fingerprint)
            if receipt:
                return receipt
            metadata = deepcopy(work.projects.get(pid).metadata)
            candidates,_ = work.assistant.page(uid,pid,500,0,
                include_graphics=self.graphics is not None and self.graphics.available(uid,pid))
            visible=[row for row in candidates if row['state']=='completed' and ai_scope.row_allowed(work.connection,uid,pid,row)]
            history=[dict(message=row['message'],answer=row['answer']) for row in visible[:6]][::-1]
            scope=ai_scope.snapshot(work.connection,uid,pid)
            if selected and not ai_scope.tool_allowed(work.connection,uid,pid,'dialogue_details'):
                raise EditError('forbidden','Selected dialogue context requires dialogue access')
        while len(bounded(history, 512*1024).encode('utf-8')) > 32 * 1024:
            history.pop(0)
        context_value = self.configuration.read(uid, pid,respect_modules=True)
        context = {key: deepcopy(context_value[key]) for key in ('id','source_locale','target_locale','prompt','prompt_mode','default_project_prompt','characters','story_context','glossary') if key in context_value}
        context['period'] = interval
        context['_module_scope']=scope
        context['navigation_modules'] = list(scope['modules'])
        plan = self.provider.prepare(provider, model)
        plan['max_output_tokens'] = self.installation_limits()['max_output_tokens']
        initial = [dict(name='project_summary')]
        if quick:
            initial.append(dict(name=quick))
        facts = self.facts(uid, pid, initial, context, interval)
        if selected:
            details=self.facts(uid,pid,[dict(name='dialogue_details',entry_id=selected['entry_id'])],context,interval)['dialogue_details']
            rows=details.get('dialogues',[])
            if len(rows)!=1 or rows[0]['document_id']!=selected['document_id']:
                raise EditError('not_found','Selected dialogue does not belong to the requested project document')
            context['selected_dialogue']=deepcopy(selected)
            # Keep explicit selection separate from model-requested details so
            # a later read tool cannot silently replace the selected evidence.
            facts['selected_dialogue']={**details,'kind':'selected_dialogue'}
        if 'graphic_upload' in body:
            if self.graphics is None:
                raise EditError('unavailable','Graphics AI actions are unavailable')
            fields(body['graphic_upload'],{'upload_id'})
            upload_id=identity(body['graphic_upload']['upload_id'])
            evidence=self.graphics.read(uid,pid,dict(name='graphic_upload_details',upload_id=upload_id))
            if evidence['upload']['state']!='ready':
                raise EditError('state','Attach a verified ready private graphic upload')
            facts['selected_graphic_upload']=evidence
        if 'graphic_image' in body:
            if self.graphics is None or plan.get('image_input') is None:
                raise EditError('image_unsupported','Choose a provider model that supports bounded images')
            image,evidence=self.graphics.prepare(uid,pid,body['graphic_image'])
            capability=plan['image_input']
            if (len(self.graphics.image(image).data)>capability['max_bytes']
                    or max(image['width'],image['height'])>capability['max_edge']):
                raise EditError('too_large','Selected image exceeds the model input envelope')
            context['_graphic_image']=image
            facts['selected_graphic']=evidence
        context_boundary(dict(context=context, facts=facts, history=history))
        now = self.clock()
        row = dict(id=uuid4().hex,project_id=pid,actor_id=uid,operation_id=op,fingerprint=fingerprint,
            message=message,state='queued',provider_plan=plan,context=context,history=history,facts=facts,
            answer=None,proposals=[],graphics_actions=[],tag_suggestions=[],navigation=None,calls_used=0,tokens_used=0,usage_known=True,
            error_code=None,lease_owner=None,lease_until=None,review_result=None,created_at=now,updated_at=now)
        with self.work(write=True) as work:
            current = self.enabled_in_work(work, uid, pid)
            receipt = self.replay_start(work.assistant,uid,pid,op,fingerprint)
            if receipt:
                return receipt
            if current.metadata != metadata:
                raise EditError('conflict', 'Project context changed; send a new assistant message')
            ai_scope.require_row(work.connection,uid,pid,row)
            if work.assistant.active(uid):
                raise EditError('busy', 'Finish or cancel the existing assistant turn first')
            capacity = work.assistant.capacity(uid)
            reserve = 2 * 1024 * 1024
            if (capacity['private_count'] >= 500 or capacity['private_bytes']+reserve > 64 * 1024 * 1024
                    or capacity['installation_count'] >= 10000 or capacity['installation_bytes']+(capacity['active_count']+1)*reserve > 512 * 1024 * 1024
                    or capacity['active_count']>=20 or capacity['operation_count']>=20000):
                raise EditError('history_limit', 'Assistant private history limit reached')
            work.assistant.insert(row)
            work.assistant.record(uid,op,fingerprint,dict(kind='admission',turn_id=row['id']))
            work.commit()
        return dict(success=True, turn=self.public(row))

    def cancel(self, uid, pid, turn_id, body):
        self.authorize(uid, pid)
        identity(turn_id)
        fields(body, {'operation_id'})
        op, fingerprint = identity(body['operation_id']), digest(['cancel', pid, turn_id, body])
        with self.work(write=True) as work:
            self.policy(work, uid, pid)
            receipt = work.assistant.operation(uid, op)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'Assistant operation conflict')
                return receipt['result']
            row = work.assistant.turn(uid, pid, turn_id)
            if not row:
                raise EditError('not_found', 'Private assistant turn not found')
            if row['state'] not in {'queued','running','uncertain'}:
                raise EditError('state', 'Assistant turn is no longer active')
            work.assistant.update(turn_id, dict(state='cancelled',lease_owner=None,lease_until=None,updated_at=self.clock()))
            result = dict(success=True, turn_id=turn_id, state='cancelled')
            work.assistant.record(uid, op, fingerprint, result)
            work.commit()
        return result

    def clear(self, uid, pid, body):
        """Erase only this account's project conversation after explicit consent."""
        self.authorize(uid,pid)
        fields(body,{'operation_id'})
        op=identity(body['operation_id'])
        fingerprint=digest(['clear',pid,body])
        with self.work(write=True) as work:
            self.policy(work,uid,pid)
            receipt=work.assistant.operation(uid,op)
            if receipt:
                if receipt['fingerprint']!=fingerprint:
                    raise EditError('operation_conflict','Assistant operation conflict')
                return receipt['result']
            if work.assistant.active(uid,pid):
                raise EditError('busy','Cancel the active turn before clearing its conversation')
            deleted=work.assistant.clear(uid,pid)
            result=dict(success=True,deleted=deleted)
            work.assistant.record(uid,op,fingerprint,result)
            work.commit()
        return result

    def recover(self, *, interrupted=False):
        with self.work(write=True) as work:
            for turn_id in work.assistant.interrupted(self.clock(),startup=interrupted):
                exchanges = work.assistant.exchanges(turn_id)
                received = bool(exchanges and exchanges[-1]['state'] == 'received')
                # Local preparation has no paid outcome to reconcile. Reuse its
                # exchange after reclaiming the lease; admitted requests remain
                # uncertain and must never be dispatched automatically again.
                prepared = not exchanges or (exchanges[-1]['state']=='dispatching'
                    and exchanges[-1]['request'] is None
                    and work.assistant_limits.reservation(exchanges[-1]['id']) is None)
                resumable = received or prepared
                if not resumable and exchanges and exchanges[-1]['state']=='dispatching':
                    work.assistant.exchange(exchanges[-1]['id'],dict(state='uncertain'))
                    work.assistant_limits.unknown(exchanges[-1]['id'])
                work.assistant.update(turn_id,dict(state='queued' if resumable else 'uncertain',error_code=None if resumable else 'uncertain',lease_owner=None,lease_until=None,updated_at=self.clock()))
            work.commit()

    def has_work(self):
        if self.feature_enabled() is not True:
            return False
        with self.work() as work:
            return work.assistant.ready(self.clock())

    def disable(self):
        """Host callback after authenticated global settings disable this feature."""
        with self.work(write=True) as work:
            if self.feature_enabled() is not True:
                work.assistant.disable(self.clock())
                work.commit()

    def claim(self, owner):
        identity(owner)
        self.recover()
        with self.work(write=True) as work:
            row = work.assistant.queued()
            if not row:
                return None
            try:
                self.enabled_in_work(work,row['actor_id'],row['project_id'])
                ai_scope.require_row(work.connection,row['actor_id'],row['project_id'],row)
                self.authorize_graphics_row(row['actor_id'],row['project_id'],row)
            except EditError as error:
                work.assistant.update(row['id'],dict(state='failed',error_code=error.code,updated_at=self.clock()))
                work.commit()
                return None
            work.assistant.update(row['id'],dict(state='running',lease_owner=owner,lease_until=self.clock()+LEASE_SECONDS,updated_at=self.clock()))
            row = work.assistant.by_id(row['id'])
            exchanges = work.assistant.exchanges(row['id'])
            work.commit()
        return dict(turn=row,exchanges=exchanges)

    def owns(self, work, turn_id, owner, *, authorize=True):
        row = work.assistant.by_id(turn_id)
        if not row or row['state'] != 'running' or row['lease_owner'] != owner or row['lease_until'] <= self.clock():
            raise EditError('cancelled', 'Assistant turn no longer owns its lease')
        if authorize:
            self.enabled_in_work(work,row['actor_id'],row['project_id'])
            ai_scope.require_row(work.connection,row['actor_id'],row['project_id'],row)
            self.authorize_graphics_row(row['actor_id'],row['project_id'],row)
        return row

    def authorize_graphics_row(self,uid,pid,row):
        names=('selected_graphic','selected_graphic_upload','list_graphics','graphic_details','graphic_tag_catalog','graphic_upload_details','graphic_image_edit_configuration','list_graphic_image_edits','get_graphic_image_edit')
        if row['context'].get('_graphic_image') or any(key in row['facts'] for key in names) or row['graphics_actions']:
            if self.graphics is None:
                raise EditError('forbidden','Graphics access is unavailable')
            self.graphics.graphics.authorize(Actor(uid),pid)

    def should_cancel(self, turn_id, owner):
        try:
            with self.work() as work:
                self.owns(work, turn_id, owner)
            return False
        except EditError:
            return True

    def reserve(self, turn_id, owner):
        with self.work(write=True) as work:
            row = self.owns(work,turn_id,owner)
            if row['calls_used'] >= 2:
                raise EditError('call_limit', 'Assistant model-call limit reached')
            pending = [item for item in work.assistant.exchanges(turn_id) if item['state']=='dispatching']
            if pending:
                if (len(pending)!=1 or pending[0]['number']!=row['calls_used']+1 or pending[0]['request'] is not None
                        or work.assistant_limits.reservation(pending[0]['id']) is not None):
                    raise EditError('state','Assistant already owns a pending exchange')
                exchange = dict(id=pending[0]['id'],number=pending[0]['number'])
            else:
                exchange = dict(id=uuid4().hex,number=row['calls_used']+1)
                work.assistant.reserve(turn_id,exchange['id'],exchange['number'],self.clock())
            # Preparing an exchange is local work. Only durable request/budget
            # admission below can make a provider call possible.
            work.assistant.update(turn_id,dict(updated_at=self.clock()))
            work.commit()
        return exchange

    def capture_request(self, turn_id, owner, exchange, system, user):
        context_boundary(dict(system=system,user=user),384*1024)
        with self.work(write=True) as work:
            row = self.owns(work,turn_id,owner)
            saved = next((item for item in work.assistant.exchanges(turn_id) if item['id']==exchange['id']),None)
            if saved is None or saved['state'] != 'dispatching':
                raise EditError('state','Assistant request does not own a pending exchange')
            if saved['request'] is not None and saved['request'] != dict(system=system,user=user):
                raise EditError('operation_conflict','Assistant request payload changed after reservation')
            installation = self.installation_limits()
            output_limit = row['provider_plan']['max_output_tokens']
            if output_limit > installation['max_output_tokens']:
                raise EditError('output_limit_changed','Assistant output budget changed; send a new message')
            image=row['context'].get('_graphic_image')
            image_tokens=0
            if image:
                if self.graphics is None:
                    raise EditError('disabled','Graphics AI is unavailable')
                self.graphics.check(row['actor_id'],row['project_id'],image)
                capability=row['provider_plan'].get('image_input')
                if not isinstance(capability,dict):
                    raise EditError('image_unsupported','Provider model cannot accept the selected image')
                image_tokens=capability['input_token_bound']
            amount = request_reservation(system,user,output_limit,image_tokens=image_tokens)
            member = work.projects.ai_chat_member(row['project_id'],row['actor_id'])
            work.assistant_limits.reserve(exchange['id'],row['actor_id'],row['project_id'],amount,output_limit,self.clock(),
                installation,account_limits(installation),member['ai_chat_limits'] if member else None,detailed_errors=True)
            work.assistant.exchange(exchange['id'],dict(request=dict(system=system,user=user)))
            work.assistant.update(turn_id,dict(calls_used=max(row['calls_used'],exchange['number']),usage_known=False,updated_at=self.clock()))
            work.commit()

    def capture_response(self, turn_id, owner, exchange, raw, tokens):
        text(raw, MAX_RESPONSE)
        if len(raw.encode('utf-8')) > MAX_RESPONSE or type(tokens) is not int or not 0 <= tokens <= 10000000:
            raise EditError('response_too_large','Assistant provider response exceeds its boundary')
        with self.work(write=True) as work:
            self.owns(work,turn_id,owner)
            saved = next((item for item in work.assistant.exchanges(turn_id) if item['id']==exchange['id']),None)
            if saved is None:
                raise EditError('state','Assistant response does not own an exchange')
            if saved['state'] == 'received':
                if saved['response'] != raw or saved['usage_tokens'] != tokens:
                    raise EditError('operation_conflict','Assistant response changed after receipt')
                return
            if saved['state'] != 'dispatching':
                raise EditError('state','Assistant response exchange is no longer pending')
            work.assistant_limits.settle(exchange['id'],tokens)
            work.assistant.exchange(exchange['id'],dict(state='received',response=raw,usage_tokens=tokens))
            exchanges=work.assistant.exchanges(turn_id)
            known=all(type(item['usage_tokens']) is int and item['usage_tokens']>0 for item in exchanges)
            work.assistant.update(turn_id,dict(tokens_used=sum(item['usage_tokens'] or 0 for item in exchanges),usage_known=known,updated_at=self.clock()))
            work.commit()

    @staticmethod
    def evidence(facts):
        rows = {}
        for value in facts.values():
            for entry in value.get('dialogues', []):
                rows[entry['id']] = entry
        return list(rows.values())

    def parse(self, row, raw, *, final=False):
        return decode(raw,final=final,evidence=self.evidence(row['facts']),
            tag_catalog=row['facts'].get('tag_catalog',{}).get('tags',[]),graphics_evidence=self.graphics_evidence(row['facts']),facts=row['facts'],
            navigation_modules=row['context'].get('navigation_modules', []))

    @staticmethod
    def graphics_evidence(facts):
        rows={}
        for value in facts.values():
            for graphic in value.get('graphics',[]):
                rows[graphic['id']]=graphic
            if isinstance(value.get('graphic'),dict):
                rows[value['graphic']['id']]=value['graphic']
        return list(rows.values())

    def tool_round(self, turn_id, owner, decoded):
        with self.work() as work:
            row = self.owns(work,turn_id,owner)
        facts = {**row['facts'],**self.facts(row['actor_id'],row['project_id'],decoded['requests'],row['context'],row['context'].get('period'))}
        context_boundary(dict(context=row['context'],facts=facts,history=row['history']))
        with self.work(write=True) as work:
            self.owns(work,turn_id,owner)
            work.assistant.update(turn_id,dict(facts=facts,updated_at=self.clock()))
            # Keep received state until call #2 has been durably reserved.
            row['facts'] = facts
            work.commit()
        return row

    def complete(self, turn_id, owner, decoded):
        if decoded.get('type') != 'answer':
            raise EditError('response_invalid','Assistant must conclude with an answer')
        with self.work(write=True) as work:
            row=self.owns(work,turn_id,owner)
            context=row['context']
            graphics_actions=decoded.get('graphics_actions',[])
            if self.graphics is not None and (context.get('_graphic_image') or graphics_actions):
                self.graphics.graphics.authorize(Actor(row['actor_id']),row['project_id'])
                if context.get('_graphic_image'):
                    self.graphics.check(row['actor_id'],row['project_id'],context['_graphic_image'])
            from .ai_assistant_navigation import resolve
            navigation = decoded.get('navigation')
            resolve(work, row, navigation)
            work.assistant.update(turn_id,dict(state='completed',answer=decoded['text'],proposals=decoded['proposals'],graphics_actions=graphics_actions,tag_suggestions=decoded['tag_suggestions'],navigation=navigation,error_code=None,lease_owner=None,lease_until=None,updated_at=self.clock()))
            for exchange in work.assistant.exchanges(turn_id):
                if exchange['state'] == 'received':
                    work.assistant.exchange(exchange['id'],dict(state='completed'))
            work.commit()

    def fail(self, turn_id, owner, code, *, uncertain=False):
        with self.work(write=True) as work:
            row = work.assistant.by_id(turn_id)
            if not row or row['state'] != 'running' or row['lease_owner'] != owner:
                return
            exchanges = work.assistant.exchanges(turn_id)
            if exchanges and exchanges[-1]['state'] == 'dispatching':
                if exchanges[-1]['request'] is None and work.assistant_limits.reservation(exchanges[-1]['id']) is None:
                    # No durable admission means execute never reached its
                    # provider transport. Do not invent a charge or unknown use.
                    uncertain=False
                work.assistant.exchange(exchanges[-1]['id'],dict(state='uncertain' if uncertain else 'failed'))
                work.assistant_limits.unknown(exchanges[-1]['id'])
            work.assistant.update(turn_id,dict(state='uncertain' if uncertain else 'failed',error_code=code,lease_owner=None,lease_until=None,updated_at=self.clock()))
            work.commit()

    def review(self, uid, pid, turn_id, body, *, kind):
        self.authorize(uid,pid,enabled=True)
        if kind != 'tags':
            raise EditError('invalid','Unsupported assistant review action')
        identity(turn_id)
        fields(body,{'operation_id'})
        op = identity(body['operation_id'])
        fingerprint = digest([kind,pid,turn_id,body])
        with self.work() as work:
            self.enabled_in_work(work,uid,pid)
            if not module_allowed(work.connection,uid,pid,'dialogues'):
                raise EditError('forbidden','Dialogue tags are unavailable')
            receipt = work.assistant.operation(uid,op)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict','Assistant operation conflict')
                return receipt['result']
            row = work.assistant.turn(uid,pid,turn_id)
            if not row or row['state'] != 'completed':
                raise EditError('state','Only your completed assistant turn can be reviewed')
            ai_scope.require_row(work.connection,uid,pid,row)
        results = []
        if self.tags:
            def authorize_review(work):
                self.enabled_in_work(work,uid,pid)
                ai_scope.require_row(work.connection,uid,pid,row)
            tags = guarded_service(self.tags,authorize_review)
            evidence={entry['id']:entry for entry in self.evidence(row['facts'])}
            for suggestion in row['tag_suggestions']:
                try:
                    command = dict(tag_ids=suggestion['tag_ids'],expected_revision=suggestion['expected_tag_revision'],operation_id=uuid5(NAMESPACE_URL,f'ai-assistant:{turn_id}:tags:{suggestion["entry_id"]}').hex)
                    tags.assign(uid,pid,suggestion['document_id'],suggestion['entry_id'],command,source='ai',
                        expected_entry_revision=evidence[suggestion['entry_id']]['revision'])
                    results.append(dict(entry_id=suggestion['entry_id'],state='applied'))
                except EditError as error:
                    results.append(dict(entry_id=suggestion['entry_id'],state='conflict',code=error.code))
        else:
            raise EditError('unavailable','This assistant review action is unavailable')
        if not results:
            raise EditError('invalid','This turn contains no suggestions of this kind')
        result = dict(success=True,kind=kind,results=results)
        with self.work(write=True) as work:
            self.enabled_in_work(work,uid,pid)
            ai_scope.require_row(work.connection,uid,pid,row)
            receipt = work.assistant.operation(uid,op)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict','Assistant operation conflict')
                return receipt['result']
            current = work.assistant.turn(uid,pid,turn_id)
            if current is not None:
                work.assistant.update(turn_id,dict(review_result={**(current['review_result'] or {}),kind:results}))
            work.assistant.record(uid,op,fingerprint,result)
            work.commit()
        return result

    def apply(self, uid, pid, turn_id, body, *, ip=''):
        self.authorize(uid,pid,enabled=True)
        identity(turn_id)
        if self.actions is None:
            raise EditError('unavailable','Assistant dialogue edit actions are unavailable')
        with self.work(write=True) as work:
            self.enabled_in_work(work,uid,pid)
            row=work.assistant.turn(uid,pid,turn_id)
            if row is not None:
                ai_scope.require_row(work.connection,uid,pid,row)
            result = self.actions.apply_in_work(work,uid,pid,turn_id,body,ip=ip)
            work.commit()
        self.actions.publish()
        return result

    def apply_graphics(self,uid,pid,turn_id,body):
        self.authorize(uid,pid,enabled=True)
        if self.graphics is None:
            raise EditError('unavailable','Graphics AI actions are unavailable')
        prepared=self.graphics.prepare_actions(self,uid,pid,turn_id,body)
        with self.work(write=True) as work:
            self.enabled_in_work(work,uid,pid)
            row=work.assistant.turn(uid,pid,turn_id)
            if row is not None:
                ai_scope.require_row(work.connection,uid,pid,row)
            result=self.graphics.apply_in_work(work,uid,pid,turn_id,body,prepared=prepared)
            work.commit()
        return result

    def apply_graphic_image_edit(self,uid,pid,turn_id,job_id,body):
        self.authorize(uid,pid,enabled=True)
        if self.graphics is None:
            raise EditError('unavailable','Graphics AI actions are unavailable')
        prepared=self.graphics.prepare_job_apply(self,uid,pid,turn_id,job_id,body)
        with self.work(write=True) as work:
            self.enabled_in_work(work,uid,pid)
            row=work.assistant.turn(uid,pid,turn_id)
            if row is not None:
                ai_scope.require_row(work.connection,uid,pid,row)
            result=self.graphics.apply_job_in_work(work,uid,pid,turn_id,job_id,body,prepared=prepared)
            work.commit()
        return result
