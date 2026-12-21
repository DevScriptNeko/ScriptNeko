"""Ephemeral presence, ordered selections and authorized live delivery."""
from dataclasses import dataclass, field
import re
import secrets
import threading
import time
from .edits import EditError

PALETTE = ('#ef4444','#f97316','#f59e0b','#84cc16','#22c55e','#14b8a6','#06b6d4','#3b82f6','#6366f1','#a855f7','#ec4899')
LINK_EDITOR_EVENTS = frozenset({'entry_updated', 'attachment_changed'})
MAX_CONNECTIONS = 512
MAX_PARTICIPANT_CONNECTIONS = 16
MAX_COMMAND_BUDGETS = 4096
COMMAND_BURST = 40
COMMAND_REFILL = 10
COMMAND_BUDGET_RETENTION = 60


def event_module(event):
    for prefixes, module in (
        (('task_', 'task.'), 'tasks'),
        (('project_graphics_', 'graphic_', 'graphics.'), 'graphics'),
        (('ai_team_', 'ai_team.', 'translation_', 'translation.'), 'translation'),
        (('chat_', 'chat.'), 'chat'),
        (('entry_', 'comment_', 'attachment_', 'dialogue_', 'editor_'), 'dialogues'),
    ):
        if event.startswith(prefixes):
            return module
    return None


@dataclass
class CommandBudget:
    tokens: float
    updated: float
    seen: float


@dataclass(eq=False)
class Connection:
    credentials: dict
    participant_id: str
    projects: dict = field(default_factory=dict)
    online: bool = False
    account_subscription: str | None = None


class Presence:
    def __init__(self, policy, send, report, connected):
        self.policy, self.send, self.report, self.connected = policy, send, report, connected
        self.chat_delivery = lambda *_: True
        self.ai_participants = lambda *_: []
        self.sessions = {}
        self.command_budgets = {}
        self.lock = threading.RLock()
        self.stream_id = secrets.token_hex(16)
        self.revision = 0

    @staticmethod
    def shape(body, fields):
        if not isinstance(body, dict) or set(body) != set(fields):
            raise EditError('invalid', 'Unsupported presence fields')
        for key in ('project_id', 'document_id', 'subscription_id'):
            if key in body and (not isinstance(body[key], str) or not re.fullmatch('[a-f0-9]{32}', body[key])):
                raise EditError('invalid', f'Invalid {key}')

    def connect(self, sid, credentials):
        # Transport cookies are snapshotted, never overwritten by command payloads.
        # Guests need a real browser session too. Their project authority is
        # subsequently checked by join; a cookie-less socket has no purpose.
        person = self.policy.account(credentials)
        identity = person['participant_id']
        now = time.monotonic()
        with self.lock:
            # A page may close during the account lookup. Socket.IO registers
            # the namespace before calling us and marks it disconnected before
            # our disconnect callback takes this same lock. Do not resurrect it.
            if not self.connected(sid):
                raise EditError('disconnected', 'Socket disconnected')
            active = {connection.participant_id for connection in self.sessions.values()}
            for key, budget in list(self.command_budgets.items()):
                if key not in active and now - budget.seen >= COMMAND_BUDGET_RETENTION:
                    del self.command_budgets[key]
            if (len(self.sessions) >= MAX_CONNECTIONS or
                    sum(connection.participant_id == identity for connection in self.sessions.values()) >= MAX_PARTICIPANT_CONNECTIONS):
                raise EditError('rate_limited', 'Too many realtime connections')
            if identity not in self.command_budgets:
                if len(self.command_budgets) >= MAX_COMMAND_BUDGETS:
                    raise EditError('rate_limited', 'Realtime connection capacity reached')
                self.command_budgets[identity] = CommandBudget(COMMAND_BURST, now, now)
            self.command_budgets[identity].seen = now
            self.sessions[sid] = Connection(dict(credentials), identity)

    def command(self, sid):
        """Bound DB work and snapshot fanout before parsing any command.

        One participant shares its budget across tabs and account sessions.
        Inactive budgets remain briefly, so reconnect cannot reset a burst;
        both retained budgets and active connections have fixed bounds.
        """
        connection = self.session(sid)
        now = time.monotonic()
        with self.lock:
            self.current(sid, connection)
            budget = self.command_budgets[connection.participant_id]
            budget.tokens = min(COMMAND_BURST, budget.tokens + max(0, now - budget.updated) * COMMAND_REFILL)
            budget.updated = budget.seen = now
            if budget.tokens < 1:
                raise EditError('rate_limited', 'Realtime command rate exceeded; retry shortly')
            budget.tokens -= 1

    def session(self, sid):
        with self.lock:
            connection = self.sessions.get(sid)
        if connection is None or not self.connected(sid):
            raise EditError('disconnected', 'Socket disconnected')
        return connection

    def current(self, sid, connection):
        if self.sessions.get(sid) is not connection or not self.connected(sid):
            raise EditError('disconnected', 'Socket disconnected')

    def join(self, sid, body):
        self.shape(body, ('project_id',))
        connection = self.session(sid)
        person = self.policy.project(connection.credentials, body['project_id'])
        with self.lock:
            self.current(sid, connection)
            if body['project_id'] not in connection.projects and len(connection.projects) >= 16:
                raise EditError('invalid', 'Too many project subscriptions')
            self.revision += 1
            row = dict(person, subscription_id=secrets.token_hex(16), selection_revision=0,
                       activity=self.revision, file_key=None, document_id=None, entry_id=None)
            connection.projects[body['project_id']] = row
        snapshot = self.publish(body['project_id'], sid)
        if snapshot is None or snapshot['subscription_id'] != row['subscription_id']:
            raise EditError('conflict', 'Subscription changed while joining')
        return dict(success=True, project_id=body['project_id'], stream_id=self.stream_id,
                    subscription_id=row['subscription_id'], participant_id=person['participant_id'], snapshot=snapshot)

    def selected(self, sid, body):
        self.shape(body, ('project_id','subscription_id','selection_revision','document_id','entry_id'))
        revision = body['selection_revision']
        if type(revision) is not int or not 1 <= revision <= 9007199254740991:
            raise EditError('invalid', 'Positive safe integer selection_revision required')
        if body['entry_id'] is not None and (type(body['entry_id']) is not int or not 1 <= body['entry_id'] <= 9007199254740991):
            raise EditError('invalid', 'Positive entry ID or null required')
        connection = self.session(sid)
        person = self.policy.project(connection.credentials, body['project_id'], selection=body)
        with self.lock:
            self.current(sid, connection)
            row = connection.projects.get(body['project_id'])
            if not row or row['subscription_id'] != body['subscription_id']:
                raise EditError('conflict', 'Join the current project stream first')
            if revision <= row['selection_revision']:
                raise EditError('conflict', 'Obsolete selection revision')
            self.revision += 1
            row.update(person, selection_revision=revision, activity=self.revision)
        self.publish(body['project_id'])
        return dict(success=True, project_id=body['project_id'], subscription_id=body['subscription_id'], selection_revision=revision)

    def authorize(self, connection, *, project_id=None, user_id=None, admin=False, guests=False, chat=False, module=None):
        try:
            person = (self.policy.project(connection.credentials, project_id, guests=guests, chat=chat, module=module)
                      if project_id is not None else self.policy.account(connection.credentials))
            if person['user_id'] is None and (project_id is None or not guests):
                return None
            if (user_id is not None and person['user_id'] != user_id) or (admin and not person['is_admin']):
                return None
            return person
        except EditError:
            return None
        except Exception:
            self.report('realtime_authorization_unavailable')
            return None

    def alive(self, sid, connection):
        with self.lock:
            return self.sessions.get(sid) is connection and self.connected(sid)

    def emit(self, event, data, *, project_id=None, user_id=None, admin=False, guests=False):
        # A socket can subscribe to multiple projects. Each scoped hint carries
        # its authoritative project ID so clients cannot apply it to another view.
        if project_id is not None:
            data = dict(data, project_id=project_id)
        if event == 'account.v1.status' and not self.policy.chat_account_visible(data.get('user_id')):
            return
        # Imports can publish thousands of graphics. Only joined editors use
        # these hints. Keep the current permission check for every recipient.
        subscribers_only = guests or event == 'project_graphics_changed'
        with self.lock:
            candidates = [(sid, c) for sid,c in self.sessions.items()
                          if not subscribers_only or project_id in c.projects]
        for sid, connection in candidates:
            person = self.authorize(connection, project_id=project_id, user_id=user_id, admin=admin,
                                    guests=guests, chat=event.startswith('chat_'), module=event_module(event))
            if not person or not self.alive(sid, connection):
                continue
            # A dialogue capability never subscribes to task, chat or future
            # administration broadcasts merely because they share a project.
            if (person.get('guest_authority') == 'link'
                    and event not in LINK_EDITOR_EVENTS | {'modules.v1.changed'}):
                continue
            if event.startswith('chat_') and not self.chat_delivery(person['user_id'], project_id, event, data):
                continue
            if not self.alive(sid,connection):
                continue
            if event == 'account.v1.status':
                if not person.get('modules', {}).get('chat', False):
                    continue
            if (event in {'account.v1.status', 'notifications.v1.changed'}
                    or event == 'modules.v1.changed' and project_id is None):
                if not connection.account_subscription:
                    continue
                self.send(event, dict(data,subscription_id=connection.account_subscription),sid)
            else:
                self.send(event, data, sid)

    def broadcast(self, project_id, event, data):
        self.emit(event, data, project_id=project_id, guests=True)

    def translation_changed(self, project_id, job_id, *, batch_id=None, area='workspace'):
        """Metadata-only hint for subscribed, currently authorized admins.

        guests=True scopes candidates to project subscriptions; admin=True
        independently excludes members and guest capabilities after rechecking
        current session/role authority. No private translation payload is sent.
        """
        identities = (project_id, job_id) + ((batch_id,) if batch_id is not None else ())
        if (any(not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value)
                for value in identities) or area not in {'logs', 'workspace'}):
            raise ValueError('Invalid translation hint')
        self.emit('translation_changed', dict(job_id=job_id, batch_id=batch_id, area=area),
                  project_id=project_id, admin=True, guests=True)

    def emit_to_user(self, user_id, event, data, *, project_id=None):
        if user_id is not None:
            self.emit(event, data, user_id=user_id, project_id=project_id)

    def notifications_changed(self, user_id):
        """Account-scoped invalidation only: no project, message or recipient data leaks."""
        if type(user_id) is not int or not 1 <= user_id <= 9007199254740991:
            raise ValueError('Invalid notification account')
        with self.lock:
            self.revision += 1
            revision = self.revision
        self.emit('notifications.v1.changed', dict(user_id=user_id, revision=revision,
            stream_id=self.stream_id), user_id=user_id)

    def modules_changed(self, kind, subject):
        """Only invalidate a current private scope after its settings commit."""
        if kind == 'account' and type(subject) is int and 0 < subject < 1 << 63:
            self.emit('modules.v1.changed', dict(kind=kind, subject_id=subject), user_id=subject)
            with self.lock:
                projects = {pid for connection in self.sessions.values()
                            if connection.credentials.get('user_id') == subject
                            for pid in connection.projects}
            for pid in projects:
                self.publish(pid)
        elif kind == 'project' and isinstance(subject, str) and re.fullmatch('[a-f0-9]{32}', subject):
            self.emit('modules.v1.changed', dict(kind=kind, subject_id=subject), project_id=subject, guests=True)
            self.publish(subject)
        else:
            raise ValueError('Invalid module invalidation scope')

    def allows(self, sid, project_id):
        with self.lock:
            connection = self.sessions.get(sid)
            subscribed = connection and project_id in connection.projects
        return bool(subscribed and self.authorize(connection, project_id=project_id, guests=True) and self.alive(sid, connection))

    def publish(self, project_id, own_sid=None):
        with self.lock:
            self.revision += 1
            revision = self.revision
            candidates = [(sid,c,dict(c.projects[project_id])) for sid,c in self.sessions.items() if project_id in c.projects]
        visible, recipients = {}, []
        for sid, connection, row in candidates:
            person = self.authorize(connection, project_id=project_id, guests=True)
            if not person or not self.alive(sid, connection):
                continue
            identity = person['participant_id']
            item = {k:row[k] for k in ('file_key','document_id','entry_id')}
            if not person.get('modules', {}).get('dialogues', False):
                item.update(file_key=None, document_id=None, entry_id=None)
            item.update({k:person[k] for k in ('participant_id','name','user_id','is_admin')})
            item['color'] = PALETTE[sum(map(ord,identity)) % len(PALETTE)]
            if identity not in visible or row['activity'] > visible[identity][0]:
                visible[identity] = row['activity'], item
            recipients.append((sid,connection,row))
        users = [item for _,item in visible.values()]
        try:
            ai_users = [{key:value for key,value in row.items() if key != 'project_id'}
                        for row in self.ai_participants(project_id)]
        except Exception:
            self.report('ai_presence_unavailable')
            ai_users = []
        own = None
        for sid, connection, row in recipients:
            # Recheck immediately before delivery; authorizing another recipient may take time.
            if not self.allows(sid,project_id) or not self.alive(sid,connection):
                continue
            person = self.authorize(connection,project_id=project_id,guests=True)
            if not person or not self.alive(sid,connection):
                continue
            with self.lock:
                current = connection.projects.get(project_id)
                if not current or current['subscription_id'] != row['subscription_id']:
                    continue
            # Link/password guest access covers dialogue editing, not AI team
            # metadata. Accounts without membership remain guest authorities.
            modules = person.get('modules', {})
            can_view_dialogues = modules.get('dialogues', False)
            visible_ai = [item for item in ai_users
                          if modules.get('graphics' if item.get('resource_kind') == 'graphics'
                                         else 'dialogues', False)]
            visible_users = (users + visible_ai if person['user_id'] is not None
                             and not person.get('guest_authority')
                             and modules.get('translation', False) else users)
            if not can_view_dialogues:
                visible_users = [dict(item, file_key=None, document_id=None, entry_id=None)
                                 for item in visible_users]
            snapshot = dict(project_id=project_id, stream_id=self.stream_id, subscription_id=row['subscription_id'], revision=revision, users=visible_users)
            self.send('presence.v1.snapshot', snapshot, sid)
            if sid == own_sid:
                own = snapshot
        return own

    def subscribe_account(self, sid, body):
        self.shape(body, ())
        connection = self.session(sid)
        person = self.policy.account(connection.credentials)
        if person['user_id'] is None:
            raise EditError('forbidden', 'Account required')
        with self.lock:
            self.current(sid, connection)
            connection.online = True
            connection.account_subscription = secrets.token_hex(16)
            self.revision += 1
            revision = self.revision
        self.emit('account.v1.status', dict(user_id=person['user_id'], online=True, revision=revision, stream_id=self.stream_id))
        return dict(success=True, user_id=person['user_id'], stream_id=self.stream_id, subscription_id=connection.account_subscription)

    def is_online(self, user_id):
        with self.lock:
            candidates = [(sid,c) for sid,c in self.sessions.items() if c.online and c.credentials.get('user_id')==user_id]
        return any(self.alive(sid,c) and (person := self.authorize(c, user_id=user_id))
                   and person.get('modules', {}).get('chat', False) for sid,c in candidates)

    def wave(self, sid, body):
        self.shape(body, ('project_id','subscription_id','to_participant_id'))
        target = body['to_participant_id']
        if not isinstance(target,str) or not re.fullmatch(r'(user:[1-9][0-9]{0,15}|guest:[a-f0-9]{64})',target):
            raise EditError('invalid', 'Invalid participant ID')
        connection = self.session(sid)
        person = self.policy.project(connection.credentials,body['project_id'])
        if person['user_id'] is None:
            raise EditError('forbidden', 'Account required to wave')
        with self.lock:
            self.current(sid,connection)
            row = connection.projects.get(body['project_id'])
            if not row or row['subscription_id'] != body['subscription_id']:
                raise EditError('conflict','Join the current project stream first')
            targets = [(s,c,dict(c.projects[body['project_id']])) for s,c in self.sessions.items()
                       if body['project_id'] in c.projects and c.projects[body['project_id']]['participant_id']==target]
        delivered = False
        for other, recipient, target_row in targets:
            if (self.allows(sid,body['project_id']) and self.allows(other,body['project_id'])
                    and self.alive(sid,connection) and self.alive(other,recipient)):
                with self.lock:
                    current = recipient.projects.get(body['project_id'])
                    if not current or current['subscription_id'] != target_row['subscription_id']:
                        continue
                self.send('presence.v1.wave', dict(project_id=body['project_id'],stream_id=self.stream_id,
                    subscription_id=target_row['subscription_id'],from_participant_id=person['participant_id'],
                    from_name=person['name'],to_participant_id=target),other)
                delivered = True
        if not delivered:
            raise EditError('not_found','Participant is no longer present')
        return dict(success=True,project_id=body['project_id'],subscription_id=body['subscription_id'],to_participant_id=target)

    def disconnect(self, sid):
        with self.lock:
            connection = self.sessions.pop(sid,None)
            if connection is not None:
                self.command_budgets[connection.participant_id].seen = time.monotonic()
            self.revision += 1
            revision = self.revision
        if connection is None:
            return
        for project_id in connection.projects:
            self.publish(project_id)
        uid = connection.credentials.get('user_id')
        if connection.online and uid is not None and not self.is_online(uid):
            self.emit('account.v1.status',dict(user_id=uid,online=False,revision=revision,stream_id=self.stream_id))

    def close(self):
        with self.lock:
            self.sessions.clear()
            self.command_budgets.clear()
