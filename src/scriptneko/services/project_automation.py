"""Durable, actor-bound parent scheduler; paid work stays in existing adapters.

Provider calls never run inside metadata writers. Dispatch reservations are
committed before network activity and unknown outcomes remain charged/reserved.
"""
from copy import deepcopy
import time
from uuid import uuid4
from scriptneko.domain.ai_team import digest, identity, integer, operation
from scriptneko.domain.project_automation import DEFAULTS, PRESETS, TERMINAL, ACTIVE, plan, public_run
from scriptneko.services.ai_team import author, fields, policy
from scriptneko.services.edits import EditError
from scriptneko.domain.ai_assistant_limits import limits, account_limits
from scriptneko.languages import LanguagePair

LEASE_SECONDS = 600
MAX_STEPS = 20000

class ProjectAutomation:
    def __init__(self, work, actions, changed=lambda *args:None, *, repository, budget_limits=None, clock=time.time):
        self.work, self.actions, self.changed, self.clock = work, actions, changed, clock
        self.repository=repository
        self.budget_limits=budget_limits

    def notify(self,pid,rid):
        try: self.changed(pid,rid)
        except Exception: pass

    def authorize(self,uid,pid):
        actor=author(uid)
        with self.work() as work:
            policy(work,actor,pid,admin=True)
            work.edits.authorize(actor,pid,'ai')
        return actor

    def configuration(self,uid,pid):
        self.authorize(uid,pid)
        return dict(success=True,experimental=True,defaults=deepcopy(DEFAULTS),presets=list(PRESETS),
                    **self.actions.describe(uid,pid))

    def preflight(self,uid,pid,value):
        self.authorize(uid,pid);desired=plan(value)
        return dict(success=True,experimental=True,plan=desired,**self.actions.preflight(uid,pid,desired))

    @staticmethod
    def owned(repo,pid,rid):
        identity(rid);row=repo.run(rid)
        if row is None or row['project_id']!=pid: raise EditError('not_found','Madman run not found')
        return row

    def read(self,uid,pid,rid,*,after=0):
        self.authorize(uid,pid);integer(after,0)
        with self.work() as work:
            repo=self.repository(work.connection);row=self.owned(repo,pid,rid)
            steps=repo.visible_steps(rid)
            projected=[{k:deepcopy(step[k])for k in ('id','position','stage','state','scope','child_id','result','error_code')}for step in steps]
            return dict(success=True,run=public_run(row),steps=projected,events=repo.events(rid,after),steps_truncated=row['steps_total']>len(projected))

    def runs(self,uid,pid):
        self.authorize(uid,pid)
        with self.work() as work:
            return dict(success=True,runs=[public_run(row)for row in self.repository(work.connection).list(pid)])

    def start(self,uid,pid,body):
        actor=self.authorize(uid,pid);fields(body,{'operation_id','confirm_cost','plan'})
        operation(body['operation_id']);desired=plan(body['plan'])
        if body['confirm_cost'] is not True: raise EditError('confirmation','Approve the bounded Madman plan and selected online services')
        fingerprint=digest(['start',pid,body]);now=self.clock()
        with self.work() as work:
            receipt=self.repository(work.connection).receipt(uid,body['operation_id'],fingerprint)
            if receipt: return receipt
        prepared=self.actions.preflight(uid,pid,desired)
        if prepared.get('blockers'):
            raise EditError('precondition','Madman preflight has blockers',current=prepared)
        steps=prepared['steps'];scope=prepared['scope']
        if not 1<=len(steps)<=MAX_STEPS: raise EditError('too_large','Madman scope exceeds its finite stage limit')
        row=dict(id=uuid4().hex,project_id=pid,actor_id=uid,operation_id=body['operation_id'],fingerprint=fingerprint,
            state='running',revision=0,plan=desired,scope=scope,turns_used=0,tokens_reserved=0,tokens_used=0,
            cost_reserved_micros=0,cost_committed_micros=0,active_seconds=0,started_at=now,updated_at=now,
            created_at=now,lease_owner=None,lease_until=None,error_code=None,stage=steps[0]['stage'],
            steps_done=0,steps_total=len(steps),result={})
        with self.work(write=True) as work:
            policy(work,actor,pid,admin=True);work.edits.authorize(actor,pid,'ai')
            repo=self.repository(work.connection);receipt=repo.receipt(uid,body['operation_id'],fingerprint)
            if receipt:return receipt
            if any(run['state']in ACTIVE for run in repo.list(pid,50)):raise EditError('conflict','Finish or stop the active Madman run first')
            repo.insert_run(row)
            for position,item in enumerate(steps):
                repo.insert_step(dict(id=uuid4().hex,run_id=row['id'],position=position,stage=item['stage'],state='pending',scope=item.get('scope',{}),data={},result={}))
            repo.event(row['id'],'started',{'experimental':True},now)
            result=dict(success=True,run=public_run(row));repo.record(uid,body['operation_id'],fingerprint,result);work.commit()
        self.notify(pid,row['id']);return result

    @staticmethod
    def active_time(run,now):
        return run['active_seconds']+(max(0,now-run['started_at'])if run['started_at']is not None else 0)

    def control(self,uid,pid,rid,body):
        actor=self.authorize(uid,pid);fields(body,{'operation_id','expected_revision','action'})
        operation(body['operation_id']);integer(body['expected_revision']);action=body['action']
        if type(action)is not str or action not in {'pause','stop','resume'}:raise EditError('invalid','Choose pause, stop or resume')
        fingerprint=digest(['control',pid,rid,body]);now=self.clock()
        with self.work(write=True)as work:
            policy(work,actor,pid,admin=True);work.edits.authorize(actor,pid,'ai');repo=self.repository(work.connection)
            receipt=repo.receipt(uid,body['operation_id'],fingerprint)
            if receipt:return receipt
            run=self.owned(repo,pid,rid)
            if run['revision']!=body['expected_revision']:raise EditError('conflict','Madman run changed')
            if run['state']in TERMINAL:raise EditError('state','Madman run is finished')
            values=dict(revision=run['revision']+1,updated_at=now)
            if action=='resume':
                if run['state']in {'running','pausing','stopping'}:raise EditError('state','Wait for the current safe unit to finish')
                if run['state']=='uncertain' or work.connection.execute("SELECT 1 FROM project_automation_dispatches WHERE run_id=? AND state='reserved' LIMIT 1",(rid,)).fetchone():raise EditError('uncertain','Reconcile the uncertain child/provider receipt before resuming; a paid call is not retried automatically')
                if any(other['id']!=rid and other['state']in ACTIVE for other in repo.list(pid,50)):raise EditError('conflict','Another Madman run owns this project')
                values.update(state='running',started_at=now,error_code=None,lease_owner=None,lease_until=None)
            else:
                if run['state']in {'running','pausing','stopping'}:
                    values['state']='stopping'if action=='stop'else'pausing'
                else: values.update(state='stopped'if action=='stop'else'paused',active_seconds=self.active_time(run,now),started_at=None)
            repo.update_run(rid,**values);run.update(values);result=dict(success=True,run=public_run(run))
            repo.event(rid,action,{},now);repo.record(uid,body['operation_id'],fingerprint,result);work.commit()
        self.notify(pid,rid);return result

    def binding_in_work(self,work,binding,actor,pid):
        repo=self.repository(work.connection);parent=repo.run(binding['run_id']);step=repo.step(binding['step_id'])
        if (parent is None or step is None or step['run_id']!=parent['id'] or parent['project_id']!=pid
                or parent['actor_id']!=actor.user_id or parent['state']!='running'):
            raise EditError('forbidden','Madman child has no approved parent')
        return parent

    def reserve_in_work(self,work,run_id,step_id,dispatch_id,tokens,*,verified_cost=None):
        """Called at the exact child dispatch boundary inside its metadata writer."""
        integer(tokens,1,1000000000);repo=self.repository(work.connection);run=repo.run(run_id);step=repo.step(step_id)
        if not run or not step or step['run_id']!=run_id or step['state']not in {'running','waiting','dispatching','received'}:
            raise EditError('forbidden','Provider dispatch is not bound to an active Madman step')
        project=policy(work,author(run['actor_id']),run['project_id'],admin=True);work.edits.authorize(author(run['actor_id']),run['project_id'],'ai')
        pair=LanguagePair.from_metadata(project.metadata)
        if 'source_locale'in run['scope']and (pair.source,pair.target)!=(run['scope']['source_locale'],run['scope']['target_locale']):raise EditError('source_changed','Madman project languages changed')
        if run['state']!='running':raise EditError('cancelled','Madman is paused or stopped')
        if self.active_time(run,self.clock())>=run['plan']['max_seconds']:raise EditError('budget','Madman active-time limit reached')
        prior=work.connection.execute('SELECT * FROM project_automation_dispatches WHERE id=?',(dispatch_id,)).fetchone()
        if prior:raise EditError('uncertain','A dispatch identity cannot authorize a second paid request')
        price=run['plan']['cost_per_turn_micros']
        if run['plan']['strict_cost']:
            if type(verified_cost)is not int or verified_cost<0:raise EditError('precondition','Provider has no verified total request-cost bound')
            price=verified_cost
        if run['turns_used']+1>run['plan']['max_turns'] or run['tokens_used']+run['tokens_reserved']+tokens>run['plan']['max_tokens'] or run['cost_committed_micros']+run['cost_reserved_micros']+price>run['plan']['max_cost_micros']:
            raise EditError('budget','Madman hard admission budget reached')
        if self.budget_limits is not None and work.assistant_limits.reservation(dispatch_id)is None:
            maximum=limits(self.budget_limits(),installation=True)
            member=work.projects.ai_chat_member(run['project_id'],run['actor_id'])
            work.assistant_limits.reserve(dispatch_id,run['actor_id'],run['project_id'],tokens,run['plan']['max_output_tokens'],self.clock(),maximum,account_limits(maximum),member['ai_chat_limits']if member else None)
        work.connection.execute('INSERT INTO project_automation_dispatches(id,run_id,step_id,tokens,cost_micros,state,created_at)VALUES(?,?,?,?,?,?,?)',(dispatch_id,run_id,step_id,tokens,price,'reserved',self.clock()))
        repo.update_run(run_id,turns_used=run['turns_used']+1,tokens_reserved=run['tokens_reserved']+tokens,cost_reserved_micros=run['cost_reserved_micros']+price,revision=run['revision']+1,updated_at=self.clock())
        repo.event(run_id,'dispatch_reserved',dict(step_id=step_id,dispatch_id=dispatch_id,tokens=tokens,cost_micros=price),self.clock())

    def reserve_image_in_work(self,work,row):
        import json
        record=work.connection.execute("SELECT r.source FROM ai_team_graphic_workflow_items i JOIN ai_team_runs r ON r.id=i.run_id WHERE i.image_job_id=?",(row['id'],)).fetchone()
        if not record:return
        binding=json.loads(record['source']).get('automation')
        if binding:self.reserve_in_work(work,binding['run_id'],binding['step_id'],row['id'],row['reserved_tokens'])

    def settle_in_work(self,work,dispatch_id,reported_tokens):
        row=work.connection.execute('SELECT * FROM project_automation_dispatches WHERE id=?',(dispatch_id,)).fetchone()
        if not row:return
        if row['state']!='reserved':return
        integer(reported_tokens,0,1000000000);repo=self.repository(work.connection);run=repo.run(row['run_id'])
        if work.assistant_limits.reservation(dispatch_id)is not None:work.assistant_limits.settle(dispatch_id,reported_tokens)
        charged=reported_tokens or row['tokens']
        # The full configured/verified cost ceiling stays committed. A reported
        # token count is not evidence of the provider invoice or a free image.
        work.connection.execute('UPDATE project_automation_dispatches SET state=?,reported_tokens=? WHERE id=?',('settled'if reported_tokens else'settled_unknown_tokens',reported_tokens,dispatch_id))
        repo.update_run(run['id'],tokens_reserved=run['tokens_reserved']-row['tokens'],tokens_used=run['tokens_used']+charged,cost_reserved_micros=run['cost_reserved_micros']-row['cost_micros'],cost_committed_micros=run['cost_committed_micros']+row['cost_micros'],revision=run['revision']+1,updated_at=self.clock())
        if reported_tokens>row['tokens']:repo.update_run(run['id'],state='needs_input',error_code='usage_bound_exceeded')

    def checkpoint(self,rid,sid,owner,**data):
        with self.work(write=True)as work:
            repo=self.repository(work.connection);run=repo.run(rid);step=repo.step(sid)
            if not run or run['lease_owner']!=owner or run['lease_until']<=self.clock():raise EditError('conflict','Madman worker lease changed')
            repo.update_step(sid,data=step['data']|deepcopy(data));work.commit()

    def capture_dispatch(self,run,step,owner,dispatch_id,tokens,*,verified_cost=None):
        with self.work(write=True)as work:
            repo=self.repository(work.connection);current=repo.run(run['id'])
            if current['lease_owner']!=owner or current['lease_until']<=self.clock():raise EditError('conflict','Madman worker lease changed')
            self.reserve_in_work(work,run['id'],step['id'],dispatch_id,tokens,verified_cost=verified_cost)
            repo.update_step(step['id'],state='dispatching',data=step['data']|{'dispatch_id':dispatch_id});work.commit()

    def capture_response(self,rid,sid,owner,text,tokens):
        if type(text)is not str or len(text.encode('utf8'))>512*1024:raise EditError('too_large','Madman response exceeds its bounded record')
        with self.work(write=True)as work:
            repo=self.repository(work.connection);run=repo.run(rid);step=repo.step(sid)
            if run['lease_owner']!=owner or run['lease_until']<=self.clock()or step['state']!='dispatching':raise EditError('conflict','Madman response lost its lease')
            self.settle_in_work(work,step['data']['dispatch_id'],tokens)
            repo.update_step(sid,state='received',data=step['data']|{'response':text});work.commit()

    def recover(self,*,interrupted=False):
        now=self.clock()
        with self.work(write=True)as work:
            repo=self.repository(work.connection)
            rows=list(work.connection.execute("SELECT id FROM project_automation_runs WHERE state IN ('running','pausing','stopping') AND lease_owner IS NOT NULL AND (? OR lease_until<=?)",(int(interrupted),now)))
            for row in rows:
                run=repo.run(row['id']);step=repo.next_step(run['id'])
                uncertain=bool(step and step['state']=='dispatching'and not step['data'].get('response'))
                repo.update_run(run['id'],state='uncertain'if uncertain else run['state'],lease_owner=None,lease_until=None,error_code='uncertain'if uncertain else None,revision=run['revision']+1,updated_at=now)
                repo.event(run['id'],'recovered',{'uncertain':uncertain},now)
            work.commit()

    def run_once(self,owner):
        self.recover();now=self.clock()
        with self.work(write=True)as work:
            repo=self.repository(work.connection)
            row=work.connection.execute("SELECT id FROM project_automation_runs WHERE state IN ('running','pausing','stopping') AND (lease_owner IS NULL OR lease_until<=?) ORDER BY created_at LIMIT 1",(now,)).fetchone()
            if not row:return None
            run=repo.run(row['id']);step=repo.next_step(run['id'])
            try:policy(work,author(run['actor_id']),run['project_id'],admin=True);work.edits.authorize(author(run['actor_id']),run['project_id'],'ai')
            except Exception as error:
                repo.update_run(run['id'],state='needs_input',error_code=getattr(error,'code','forbidden'),revision=run['revision']+1,updated_at=now);work.commit();return run['id']
            if step is None:
                unresolved=work.connection.execute("SELECT 1 FROM project_automation_dispatches WHERE run_id=? AND state='reserved' LIMIT 1",(run['id'],)).fetchone()
                state='uncertain'if unresolved else'completed_with_issues'if repo.has_issues(run['id'])else'completed'
                repo.update_run(run['id'],state=state,stage='complete',error_code='uncertain'if unresolved else None,active_seconds=self.active_time(run,now),started_at=None,revision=run['revision']+1,updated_at=now);repo.event(run['id'],'finished',{'state':state},now);work.commit();return run['id']
            repo.update_run(run['id'],lease_owner=owner,lease_until=now+LEASE_SECONDS,stage=step['stage'])
            if step['state']=='pending':repo.update_step(step['id'],state='running');step['state']='running'
            work.commit()
        outcome=None
        try:
            if run['state']in {'pausing','stopping'}:
                settled=self.actions.halt(run,step)
                outcome=dict(waiting=True)if not settled else dict(controlled=True)
            elif self.active_time(run,self.clock())>=run['plan']['max_seconds']:raise EditError('budget','Madman active-time limit reached')
            else:outcome=self.actions.advance(self,run,step,owner)
        except Exception as error:
            code=getattr(error,'code','provider');uncertain=bool(isinstance(error,(TimeoutError,ConnectionError))or getattr(error,'uncertain',False)or code in {'uncertain','timeout','network'})
            outcome=dict(error=code if code in {'uncertain','timeout','network','budget','forbidden','conflict','source_changed','provider_changed','input','invalid','unavailable','precondition','too_large','response_invalid','confirmation','unsupported'}else'unavailable',uncertain=uncertain)
        with self.work(write=True)as work:
            repo=self.repository(work.connection);current=repo.run(run['id']);current_step=repo.step(step['id'])
            if current['lease_owner']!=owner:raise EditError('conflict','Madman worker lease changed')
            values=dict(lease_owner=None,lease_until=None,revision=current['revision']+1,updated_at=self.clock())
            # A durable dispatch intent without a received response is never
            # evidence that the provider call was free, even for an unexpected
            # local exception. Keep its reservation and require reconciliation.
            if outcome.get('error') and current_step['state']=='dispatching' and not current_step['data'].get('response'):
                outcome['uncertain']=True
            if not outcome.get('error') and current['steps_total']+len(outcome.get('steps',[]))>MAX_STEPS:
                outcome=dict(error='too_large')
            if outcome.get('error'):
                state='uncertain'if outcome.get('uncertain')else'budget_exhausted'if outcome['error']=='budget'else'needs_input'
                values.update(state=state,error_code=outcome['error'],active_seconds=self.active_time(current,self.clock()),started_at=None)
                repo.update_step(step['id'],state='uncertain'if outcome.get('uncertain')else'waiting',error_code=outcome['error'])
            elif outcome.get('controlled'):
                values.update(state='stopped'if current['state']=='stopping'else'paused',active_seconds=self.active_time(current,self.clock()),started_at=None)
            elif outcome.get('waiting'):
                repo.update_step(step['id'],state='waiting',child_id=outcome.get('child_id',current_step['child_id']),data=current_step['data']|outcome.get('data',{}))
            else:
                additions=outcome.get('steps',[])
                position=current['steps_total']
                for offset,item in enumerate(additions):repo.insert_step(dict(id=uuid4().hex,run_id=run['id'],position=position+offset,stage=item['stage'],state='pending',scope=item.get('scope',{}),data={},result={}))
                issues=outcome.get('issues',[]);repo.update_step(step['id'],state='issues'if issues else'completed',child_id=outcome.get('child_id',current_step['child_id']),result=outcome.get('result',{})|({'issues':issues}if issues else{}),error_code=None,data=current_step['data']|outcome.get('data',{}))
                values.update(steps_done=current['steps_done']+1,steps_total=current['steps_total']+len(additions),error_code=None)
                if outcome.get('result',{}).get('patch'):values['result']=current['result']|{'patch':outcome['result']['patch']}
            repo.update_run(run['id'],**values);repo.event(run['id'],'progress',{'step_id':step['id'],'stage':step['stage'],'state':values.get('state',current['state'])},self.clock());work.commit()
        self.notify(run['project_id'],run['id']);return run['id']
