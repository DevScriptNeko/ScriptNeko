"""Private, cancellable character suggestions; normal configuration owns writes."""
from copy import deepcopy
import json
import re
import time
from uuid import uuid4

from scriptneko.domain import character_gender as protocol
from scriptneko.domain.ai_assistant_limits import (DEFAULT_INSTALLATION_LIMITS,
    account_limits, request_reservation, validate_installation)
from scriptneko.sdk import Cancellation, Invocation
from scriptneko.sdk._scope import invocation_scope
from .edits import EditError
from .projects import ProjectsService, ProjectError
from .project_configuration import configuration


def context_marker(project):
    return protocol.digest([project.metadata.get('_configuration'),
        project.metadata.get('source_locale'), project.metadata.get('target_locale'),
        project.metadata.get('engine')])


def sample(row):
    value = dict(row)
    source, clipped = protocol.clip_source(value['source'])
    return dict(entry_id=value['entry_id'], document_id=value['document_id'],
                revision=value['revision'], speaker=value['speaker'], source=source,
                truncated=bool(clipped or value['truncated']), sample_id='e' + str(value['entry_id']))


class CharacterGenderChecks:
    def __init__(self, work, configuration_service, provider, submit, *,
                 budget_limits=lambda: dict(DEFAULT_INSTALLATION_LIMITS),
                 stopping=lambda: False, clock=time.time):
        self.work, self.configuration, self.provider = work, configuration_service, provider
        self.submit, self.budget_limits, self.stopping, self.clock = submit, budget_limits, stopping, clock

    @staticmethod
    def policy(work, uid, pid):
        try:
            project = ProjectsService._project(work.projects, uid, pid, admin=True)
            from scriptneko.domain.module_access import require_module
            for module in ('characters', 'dialogues', 'translation'):
                require_module(work.connection, uid, pid, module, metadata=project.metadata)
            return project
        except ProjectError as error:
            raise EditError(error.code, str(error)) from None

    def authorize(self, uid, pid):
        if type(uid) is not int or uid < 1:
            raise EditError('sign_in_required', 'An authenticated administrator is required')
        protocol.identity(pid)
        with self.work() as work:
            return self.policy(work, uid, pid)

    def settings(self, uid, pid):
        self.authorize(uid, pid)
        config = self.configuration.read(uid, pid, admin=True)
        providers = self.provider.describe()
        with self.work() as work:
            self.policy(work, uid, pid)
            limits = validate_installation(self.budget_limits())
            used = work.assistant_limits.totals(self.clock(), uid=uid)
        default = config['engine'] if config['engine'] in {row['id'] for row in providers} else ''
        return dict(success=True, providers=providers, default_provider=default,
                    max_samples=protocol.MAX_SAMPLES, can_apply=True,
                    configuration_revision=config['revision'],
                    budget=dict(limits=account_limits(limits), used=used))

    @staticmethod
    def public(row, *, stale=False):
        payload = row['payload']
        plan = payload.get('provider_plan') or {}
        return dict(id=row['id'], project_id=row['project_id'], state=row['state'],
                    character_id=payload['character_id'], character_hash=payload['character_hash'],
                    configuration_revision=payload['configuration_revision'],
                    sample_count=len(payload['samples']), mapping=payload['mapping'],
                    provider=plan.get('provider', ''), model=plan.get('model', ''),
                    result=deepcopy(row['result']), error_code=row['error_code'], stale=stale,
                    calls_used=int(row['dispatched']), tokens_used=row['tokens_used'],
                    usage_known=bool(row['usage_known']))

    def owned(self, work, uid, pid, jid):
        protocol.identity(jid)
        row = work.character_gender.get(jid)
        if row is None or row['actor_id'] != uid or row['project_id'] != pid:
            raise EditError('not_found', 'Private character check not found')
        return row

    def read(self, uid, pid, jid):
        self.authorize(uid, pid)
        with self.work() as work:
            project = self.policy(work, uid, pid)
            row = self.owned(work, uid, pid, jid)
            stale = context_marker(project) != row['payload']['context_marker']
            if row['state'] == 'completed' and not stale:
                try:
                    self.verify(work, project, row['payload'])
                except EditError as error:
                    if error.code != 'conflict':
                        raise
                    stale = True
            return dict(success=True, check=self.public(row, stale=stale))

    def start(self, uid, pid, body):
        self.authorize(uid, pid)
        required = {'operation_id', 'character_id', 'configuration_revision', 'provider', 'model', 'confirm_cost'}
        if type(body) is not dict or set(body) - required - {'sample_limit'} or not required <= set(body):
            raise EditError('invalid', 'Expected character identity, revision, provider and cost approval')
        op, cid = protocol.identity(body['operation_id']), protocol.identity(body['character_id'])
        rev = body['configuration_revision']
        if type(rev) is not str or not re.fullmatch('[a-f0-9]{64}', rev):
            raise EditError('invalid', 'A configuration revision is required')
        for key, maximum in (('provider', 100), ('model', 200)):
            if type(body[key]) is not str or len(body[key]) > maximum:
                raise EditError('invalid', 'Invalid provider or model')
        maximum = body.get('sample_limit', 30)
        if type(maximum) is not int or not 1 <= maximum <= 30:
            raise EditError('invalid', 'Sample count must be 1 to 30')
        if body['confirm_cost'] is not True:
            raise EditError('confirmation', 'Approve AI provider costs before checking characters')
        fingerprint = protocol.digest([pid, body])
        with self.work() as work:
            self.policy(work, uid, pid)
            prior = work.character_gender.operation(uid, op)
            if prior:
                if prior['fingerprint'] != fingerprint or prior['project_id'] != pid:
                    raise EditError('operation_conflict', 'Character-check operation was already used')
                return dict(success=True, check=self.public(prior))
        config = self.configuration.read(uid, pid, admin=True)
        if config['revision'] != rev:
            raise EditError('conflict', 'Save/reload character configuration before an AI check')
        character = next((row for row in config['characters'] if row['id'] == cid), None)
        if character is None:
            raise EditError('not_found', 'Character not found')
        speakers, mapping = list(character['speakers']), 'canonical'
        if not speakers:
            name = character['name']
            if (name and len(name) <= 512 and sum(row['name'] == name for row in config['characters']) == 1
                    and not any(name in row['speakers'] for row in config['characters'])):
                speakers, mapping = [name], 'exact_name_unlinked'
        with self.work() as work:
            project = self.policy(work, uid, pid)
            marker = context_marker(project)
            rows = work.character_gender.samples(pid, speakers, maximum) if speakers else []
        samples = [sample(row) for row in rows]
        payload = dict(character_id=cid, character_hash=protocol.digest(character),
            configuration_revision=rev, context_marker=marker, mapping=mapping,
            current_hint=character['gender'], samples=samples, source_locale=config['source_locale'],
            target_locale=config['target_locale'], provider_plan=None)
        if samples:
            provider = body['provider'] or config['engine']
            payload['provider_plan'] = self.provider.prepare(provider, body['model'])
            limits = validate_installation(self.budget_limits())
            payload['provider_plan']['max_output_tokens'] = min(protocol.MAX_OUTPUT_TOKENS, limits['max_output_tokens'])
            payload['system'], payload['user'] = protocol.prompt(character, samples, config['target_locale'])
        if len(json.dumps(payload, ensure_ascii=False).encode('utf-8')) > 128 * 1024:
            raise EditError('too_large', 'Character check exceeds its storage boundary')
        jid, now = uuid4().hex, self.clock()
        with self.work(write=True) as work:
            project = self.policy(work, uid, pid)
            prior = work.character_gender.operation(uid, op)
            if prior:
                if prior['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'Character-check operation was already used')
                return dict(success=True, check=self.public(prior))
            self.verify(work, project, payload)
            count, size, total, total_size, active = work.character_gender.capacity(uid)
            if count >= 5000 or size + 128 * 1024 > 128 * 1024**2 or total >= 50000 or total_size + 128 * 1024 > 512 * 1024**2 or active >= 8:
                raise EditError('too_large', 'Private character-check capacity is exhausted')
            if work.character_gender.active(uid):
                raise EditError('busy', 'Wait for or cancel the active character check')
            result = None if samples else dict(gender='unknown', confidence='low', reason='',
                reason_code='no_dialogues', evidence=[], suggested_hint=None, requires_review=True)
            work.character_gender.insert(dict(id=jid, project_id=pid, actor_id=uid, operation_id=op,
                fingerprint=fingerprint, state='queued' if samples else 'completed', payload=payload,
                result=json.dumps(result) if result is not None else None, error_code=None,
                dispatched=0, response_received=0, tokens_used=0, usage_known=1, created_at=now, updated_at=now))
            # Repository serializes only payload; result is explicitly JSON at insertion.
            work.commit()
        if samples:
            try:
                self.submit(self.run, jid)
            except Exception:
                self.fail(jid, 'unavailable')
        return self.read(uid, pid, jid)

    @staticmethod
    def verify(work, project, payload):
        if context_marker(project) != payload['context_marker']:
            raise EditError('conflict', 'Character configuration changed during the check')
        character = next((row for row in configuration(project)['characters'] if row['id'] == payload['character_id']), None)
        if character is None or protocol.digest(character) != payload['character_hash']:
            raise EditError('conflict', 'Character changed during the check')
        for expected in payload['samples']:
            current = work.character_gender.current_sample(project.id, expected['entry_id'])
            if current is None or sample(current) != expected:
                raise EditError('conflict', 'Sampled dialogue changed during the check')

    def cancelled(self, jid):
        if self.stopping():
            return True
        with self.work() as work:
            row = work.character_gender.get(jid)
            return row is None or row['state'] != 'running'

    def cancel(self, uid, pid, jid):
        self.authorize(uid, pid)
        with self.work(write=True) as work:
            self.policy(work, uid, pid)
            row = self.owned(work, uid, pid, jid)
            if row['state'] in {'queued', 'running'}:
                work.character_gender.update(jid, state='cancelled', error_code='cancelled', updated_at=self.clock())
                work.commit()
        return self.read(uid, pid, jid)

    def run(self, jid):
        try:
            if self.stopping():
                raise EditError('cancelled', 'Application is stopping')
            with self.work(write=True) as work:
                row = work.character_gender.get(jid)
                if row is None or row['state'] != 'queued':
                    return
                project = self.policy(work, row['actor_id'], row['project_id'])
                payload = row['payload']
                self.verify(work, project, payload)
                self.provider.check(payload['provider_plan'])
                limits = validate_installation(self.budget_limits())
                output = payload['provider_plan']['max_output_tokens']
                if output > limits['max_output_tokens']:
                    raise EditError('output_limit_changed', 'AI output limit changed before dispatch')
                amount = request_reservation(payload['system'], payload['user'], output)
                work.assistant_limits.reserve(jid, row['actor_id'], row['project_id'], amount,
                    output, self.clock(), limits, account_limits(limits), detailed_errors=True)
                work.character_gender.update(jid, state='running', dispatched=1, updated_at=self.clock())
                work.commit()
            cancellation = Cancellation(lambda: self.cancelled(jid))
            with invocation_scope(Invocation(project_id=row['project_id'], actor_id=row['actor_id'],
                    request_id=jid, surface='character_gender', readonly=True, cancellation=cancellation)):
                cancellation.check()
                result = self.provider.generate(row)
                tokens = result.tokens
                if type(tokens) is not int or tokens < 0:
                    tokens = 0
                with self.work(write=True) as work:
                    work.assistant_limits.settle(jid, tokens)
                    work.character_gender.update(jid, response_received=1, tokens_used=tokens,
                        usage_known=int(tokens > 0), updated_at=self.clock())
                    work.commit()
                cancellation.check()
                suggestion = protocol.response(result.text, payload['samples'])
                self.provider.check(payload['provider_plan'])
                with self.work(write=True) as work:
                    project = self.policy(work, row['actor_id'], row['project_id'])
                    self.verify(work, project, payload)
                    current = work.character_gender.get(jid)
                    if current['state'] != 'running' or self.stopping():
                        raise EditError('cancelled', 'Character check was cancelled')
                    work.character_gender.update(jid, state='completed', result=suggestion, updated_at=self.clock())
                    work.commit()
        except Exception as error:
            code = getattr(error, 'code', '')
            allowed = {'forbidden', 'not_found', 'disabled', 'provider_changed', 'conflict', 'cancelled',
                       'budget', 'budget_calls', 'budget_tokens', 'budget_request', 'budget_unreconciled',
                       'output_limit_changed', 'response_invalid', 'too_large', 'input'}
            self.fail(jid, code if code in allowed else 'uncertain')

    def fail(self, jid, code):
        with self.work(write=True) as work:
            row = work.character_gender.get(jid)
            if row is None or row['state'] == 'completed':
                return
            if row['dispatched'] and not row['response_received']:
                work.assistant_limits.unknown(jid)
            state = 'cancelled' if row['state'] == 'cancelled' else 'uncertain' if code == 'uncertain' else 'failed'
            work.character_gender.update(jid, state=state, error_code=code,
                usage_known=int(not row['dispatched'] or row['response_received'] and row['usage_known']), updated_at=self.clock())
            work.commit()

    def recover(self):
        # A restart never implicitly repeats an external model request.
        with self.work(write=True) as work:
            rows = work.connection.execute("SELECT id,dispatched FROM character_gender_checks WHERE state IN ('queued','running')").fetchall()
            for row in rows:
                if row['dispatched']:
                    work.assistant_limits.unknown(row['id'])
                work.character_gender.update(row['id'], state='uncertain' if row['dispatched'] else 'failed',
                    error_code='interrupted', usage_known=int(not row['dispatched']), updated_at=self.clock())
            work.commit()
