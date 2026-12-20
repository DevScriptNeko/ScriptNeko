"""Explicit human confirmation of chat suggestions through the editing service.

No provider call or task scheduling happens here. All selected dialogue changes
and the private assistant receipt commit together in the caller's transaction.
"""
from copy import deepcopy
import json
from uuid import NAMESPACE_URL, uuid5

from scriptneko.domain.ai_assistant import decode, digest, fields, identity
from scriptneko.services.edits import Actor, Edit, EditError


class AiAssistantChanges:
    def __init__(self, edits):
        self.edits = edits

    @staticmethod
    def evidence(facts):
        return {entry['id']:entry for value in facts.values() for entry in value.get('dialogues', [])}

    @staticmethod
    def can_edit(work, uid, pid):
        actor = Actor(uid)
        policy = work.edits.authorize(actor, pid, 'editor')
        # A chat grant is read authority, never a replacement for project roles.
        if not policy['admin'] and not set(work.edits.roles(uid, pid)) & {'translator', 'editor', 'proofreader'}:
            raise EditError('role_forbidden', 'A project translation role is required to apply suggestions')
        return actor

    def apply_in_work(self, work, uid, pid, turn_id, body, *, ip=''):
        identity(pid)
        identity(turn_id)
        fields(body, {'operation_id', 'proposal_indexes', 'confirm'})
        op = identity(body['operation_id'])
        indexes = body['proposal_indexes']
        if body['confirm'] is not True:
            raise EditError('confirmation', 'Confirm the displayed dialogue changes before applying')
        if (type(indexes) is not list or not 1 <= len(indexes) <= 10
                or any(type(value) is not int or not 0 <= value < 10 for value in indexes)
                or len(set(indexes)) != len(indexes)):
            raise EditError('invalid', 'Select 1–10 unique suggestion indexes')
        fingerprint = digest(['apply', pid, turn_id, body])
        actor = self.can_edit(work, uid, pid)
        receipt = work.assistant.operation(uid, op)
        if receipt:
            if receipt['fingerprint'] != fingerprint:
                raise EditError('operation_conflict', 'Assistant operation was already used for another command')
            return deepcopy(receipt['result'])
        if work.assistant.capacity(uid)['operation_count'] >= 20000:
            raise EditError('budget', 'Assistant private operation limit reached')
        row = work.assistant.turn(uid, pid, turn_id)
        if not row or row['state'] != 'completed':
            raise EditError('state', 'Only your completed assistant suggestions can be applied')
        reviewed = deepcopy(row['review_result']) if type(row['review_result']) is dict else {}
        prior = reviewed.get('changes', {})
        applied = set(prior.get('proposal_indexes', []))
        if applied & set(indexes):
            raise EditError('state', 'A selected suggestion has already been applied')
        evidence = self.evidence(row['facts'])
        # Revalidate the stored host journal, including exact supplied revision
        # and non-truncated evidence. This is not a model-selected edit command.
        decode(json.dumps(dict(type='answer',text=row['answer'],proposals=row['proposals'],tag_suggestions=[])),
               final=True,evidence=evidence.values())
        if any(index >= len(row['proposals']) for index in indexes):
            raise EditError('invalid', 'Selected suggestion does not exist')
        edits = []
        for index in indexes:
            proposal = row['proposals'][index]
            saved = evidence[proposal['entry_id']]
            if proposal['target_text'] == saved['target_text']:
                raise EditError('state', 'This suggestion does not change the translation')
            current = work.edits.entry(proposal['entry_id'])
            if not current or (current['project_id'],current['document_id']) != (pid,saved['document_id']):
                raise EditError('not_found', 'Suggested dialogue no longer belongs to the project')
            if (current['revision'] != proposal['expected_revision']
                    or (current['source_text'] or '') != saved['source_text']
                    or (current['target_text'] or '') != saved['target_text']):
                raise EditError('conflict', 'Dialogue changed since the assistant reviewed it; obtain a new suggestion')
            edits.append(Edit(pid,saved['document_id'],proposal['entry_id'],proposal['expected_revision'],
                {'target_text':proposal['target_text']}))
        edit_op = uuid5(NAMESPACE_URL,f'ai-assistant-apply:{uid}:{pid}:{turn_id}:{op}').hex
        canonical = self.edits.apply_in_work(work, actor, edits, edit_op, surface='editor', ip=ip)
        result = dict(success=True,turn_id=turn_id,operation_id=op,edit_operation_id=edit_op,
            proposal_indexes=list(indexes),entries=[{key:entry[key] for key in ('id','document_id','revision','target_text')} for entry in canonical['entries']])
        work.assistant.record(uid,op,fingerprint,result)
        cumulative_entries = {entry['id']:entry for entry in prior.get('entries', [])}
        cumulative_entries.update({entry['id']:entry for entry in result['entries']})
        reviewed['changes'] = dict(proposal_indexes=sorted(applied | set(indexes)),
            entries=list(cumulative_entries.values()))
        work.assistant.update(turn_id,dict(review_result=reviewed))
        return result

    def publish(self):
        self.edits.publish()
