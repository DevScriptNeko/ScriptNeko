"""Bounded background runner for autonomous final-stage localization decisions.

The domain service owns claims, durable attempts, authorization and recovery.
The application's existing executor owns worker lifetime and Flask context.
"""
from threading import Lock
from uuid import uuid4

from scriptneko.sdk import Cancellation, Invocation
from scriptneko.sdk._scope import invocation_scope
from scriptneko.services.edits import EditError


class AiTeamRunner:
    def __init__(self, runtime, team, provider):
        self.runtime, self.team, self.provider = runtime, team, provider
        self.lock = Lock()
        self.executor = None
        self.future = None

    def tick(self):
        """Admit at most one worker, including the existing in-flight call."""
        if not self.runtime.closing.is_set():
            self.runtime.ai_team_presence.tick()
        with self.lock:
            if self.future is not None:
                if not self.future.done():
                    return
                if not self.future.cancelled() and self.future.exception() is not None:
                    self.runtime.error_logger.error('{"event":"ai_team_worker_error"}')
                self.future = None
            if self.runtime.closing.is_set():
                return
            if self.executor is None:
                self.executor = self.runtime.executor(1)
            self.future = self.executor.submit(self.run_once)

    def run_once(self):
        if self.runtime.closing.is_set():
            return None
        owner = uuid4().hex
        claimed = self.team.claim(owner)
        if claimed is None:
            return None
        run, attempt = claimed['run'], claimed['attempt']
        identity, attempt_id = run['id'], attempt['id']
        try:
            if self.runtime.closing.is_set():
                self.team.fail_attempt(identity, attempt_id, owner, 'cancelled', uncertain=False)
                return None
            cancellation = Cancellation(lambda: self.runtime.closing.is_set()
                                        or self.team.should_cancel(identity, owner))
            with invocation_scope(Invocation(project_id=run['project_id'], actor_id=run['actor_id'],
                request_id=attempt_id, surface='ai_team', readonly=True,
                cancellation=cancellation)):
                cancellation.check()
                role = attempt['role']
                if claimed.get('workflow'):
                    workflow=self.team.graphics_workflow
                    if claimed.get('recovered'):
                        result=workflow.provider.parse_saved(claimed)
                    else:
                        result=workflow.provider.execute(claimed,
                            on_response=lambda text,tokens:workflow.capture_response(identity,attempt_id,owner,text,tokens),
                            on_request=lambda payload:workflow.capture_request(identity,attempt_id,owner,payload))
                    workflow.complete_attempt(identity,attempt_id,owner,result)
                    return identity
                elif claimed.get('recovered'):
                    result = self.provider.parse_saved(role, run, attempt, claimed['context'],
                        claimed['entries'], claimed['roleplan'])
                else:
                    result = self.provider.execute(role, run, attempt, claimed['context'],
                        claimed['entries'], claimed['roleplan'],
                        on_response=lambda text, tokens: self.team.capture_response(
                            identity, attempt_id, owner, text, tokens),
                        on_request=lambda system, user: self.team.capture_request(
                            identity, attempt_id, owner, system, user))
                self.team.complete_attempt(identity, attempt_id, owner, result)
            return identity
        except Exception as error:
            # Never copy provider exceptions, credentials, prompts or arbitrary
            # model text into public failures or application logs.
            code = getattr(error, 'code', '')
            known = {'invalid', 'input', 'forbidden', 'conflict', 'cancelled', 'locked',
                     'provider_changed', 'source_changed', 'context_changed',
                     'response_invalid', 'response_too_large', 'budget', 'lease',
                     'stale', 'rate_limit', 'unavailable'}
            uncertain = (isinstance(error, (TimeoutError, ConnectionError))
                         or getattr(error, 'uncertain', False)
                         or code in {'network', 'timeout', 'uncertain'})
            try:
                self.team.fail_attempt(identity, attempt_id, owner,
                    code if code in known else 'uncertain' if uncertain else 'provider',
                    uncertain=uncertain)
            except EditError as ownership:
                if ownership.code != 'conflict':
                    raise
                # An expired/replaced lease cannot mutate its successor's state.
            return identity
