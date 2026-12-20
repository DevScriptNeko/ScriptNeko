"""Native drafts survive navigation, uncertain HTTP results and process exit."""
import json
import os
from pathlib import Path
from uuid import uuid4


class DraftStore:
    def __init__(self, path):
        self.path = Path(path)
        self.records = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}

    def persist(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + '.' + uuid4().hex + '.tmp')
        try:
            temporary.write_text(json.dumps(self.records, ensure_ascii=False), encoding='utf-8')
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def get(self, identity):
        return self.records.get(str(identity))

    def edit(self, entry, text):
        draft = self.records.setdefault(str(entry['id']), {'content': text, 'revision': entry.get('revision')})
        draft['content'] = text
        self.persist()
        return draft

    def begin(self, entry, text):
        draft = self.edit(entry, text)
        if draft.get('unverified'):
            raise ValueError('Explicit legacy draft review required')
        for field in ('project_id', 'document_id'):
            if not isinstance(entry.get(field), str) or not entry[field]:
                raise ValueError('Reload native entry identity before saving')
        draft.setdefault('request', {'id': entry['id'], 'content': text,
                                    'expected_revision': draft['revision'], 'operation_id': uuid4().hex})
        command = draft['request']
        if command.get('id') != entry['id']:
            raise ValueError('Draft entry identity mismatch')
        for field in ('project_id', 'document_id'):
            if field in command and command[field] != entry[field]:
                raise ValueError('Draft document identity mismatch')
            command[field] = entry[field]
        self.persist()
        return dict(command)

    def finish(self, identity, text, result):
        draft = self.get(identity)
        if not draft:
            return
        if result.get('success'):
            saved = result['entries'][0]
            draft['revision'] = max(draft['revision'], saved['revision'])
            draft.pop('request', None)
            if draft.get('remote', {}).get('revision', -1) <= saved['revision']:
                draft.pop('remote', None)
            if draft['content'] == text and not draft.get('remote') and draft['revision'] <= saved['revision']:
                self.records.pop(str(identity), None)
        elif not result.get('uncertain'):
            if result.get('code') == 'conflict':
                if result['current']['revision'] >= draft.get('remote', {}).get('revision', -1):
                    draft['remote'] = result['current']
            if result.get('code') and result['code'] != 'operation_conflict':
                draft.pop('request', None)
        self.persist()

    def resolve(self, identity, local):
        draft = self.get(identity)
        remote = draft['remote']
        if local:
            draft['revision'] = remote['revision']
            draft.pop('request', None)
            draft.pop('remote', None)
            draft.pop('unverified', None)
        else:
            del self.records[str(identity)]
        self.persist()
        return remote
