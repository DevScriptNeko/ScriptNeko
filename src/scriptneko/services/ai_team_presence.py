"""Server-owned, ephemeral AI participants; never accounts or edit locks."""
from threading import Lock
import time

ROLE_COLORS = {'translator':'#a78bfa', 'proofreader':'#60a5fa', 'lore':'#34d399', 'coordinator':'#fb7185',
               'graphic_detector':'#22d3ee','graphic_editor':'#a78bfa','graphic_quality':'#fbbf24'}


class AiTeamPresence:
    def __init__(self, work, changed=lambda *_:None, *, clock=time.time):
        self.work, self.changed, self.clock = work, changed, clock
        self.last = {}
        self.lock = Lock()

    def snapshot(self, project_id=None):
        """Only a currently owned real attempt is shown, with its whole batch."""
        result, seen = [], set()
        with self.work() as work:
            for row in work.ai_presence.active(self.clock(), project_id):
                if row['id'] in seen or row['role'] not in ROLE_COLORS:
                    continue
                seen.add(row['id'])
                if row['kind']=='graphics':
                    import re
                    automation=row.get('source',{}).get('workflow')=='graphics_localization'
                    identities=([row.get('active_graphic_id')] if automation else
                        [graphic.get('graphic_id') for graphic in row['snapshot'].get('graphics',[]) if type(graphic) is dict])
                    if not 1<=len(identities)<=5 or any(type(value) is not str or not re.fullmatch('[a-f0-9]{32}',value) for value in identities) or len(set(identities))!=len(identities):continue
                    current=work.ai_presence.graphics(row['project_id'],identities)
                    if len(current)!=len(identities):continue
                    role=row['role']
                    result.append(dict(participant_id='ai:'+row['id']+':'+role,kind='ai',resource_kind='graphics',
                        role=role,name='AI · '+role,color=ROLE_COLORS[role],user_id=None,is_admin=False,
                        file_key='',document_id=None,entry_id=None,entry_ids=[],graphic_id=current[0] if len(current)==1 else None,
                        graphic_ids=current,project_id=row['project_id']))
                    continue
                entries = row['snapshot'].get('entries', [])
                identities = [entry['id'] for entry in entries if type(entry) is dict
                    and type(entry.get('id')) is int and 0 < entry['id'] <= 9007199254740991]
                if not 1 <= len(identities) <= 50 or len(set(identities)) != len(identities):
                    continue
                current = work.ai_presence.entries(row['project_id'],row['document_id'],identities)
                if len(current) != len(identities):
                    continue
                role = row['role']
                result.append(dict(participant_id='ai:'+row['id']+':'+role,
                    kind='ai',role=role,name='AI · '+role,color=ROLE_COLORS[role],
                    resource_kind='dialogues',
                    user_id=None,is_admin=False,file_key=row['file_key'],document_id=row['document_id'],
                    entry_id=current[0] if len(current)==1 else None,entry_ids=current,
                    project_id=row['project_id']))
        return result

    def tick(self):
        """Expire avatars when a lease ends, even without a human presence command."""
        grouped = {}
        for row in self.snapshot():
            grouped.setdefault(row['project_id'], []).append(row['participant_id'])
        with self.lock:
            previous, self.last = self.last, grouped
        for project_id in previous.keys() | grouped.keys():
            if previous.get(project_id) != grouped.get(project_id):
                self.changed(project_id)
