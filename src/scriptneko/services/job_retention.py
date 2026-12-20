"""Review a bounded terminal scope, then atomically compact that exact scope."""

from hashlib import sha256
import json
import re
import time
from .accounts import AccountError
from .projects import ProjectError
from .translation_events import ignore_translation_change, notify_projects


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


class JobRetention:
    def __init__(self, work, identity, clock=time.time, *, changed=ignore_translation_change):
        self.work, self.identity, self.clock = work, identity, clock
        self.changed = changed

    def authorize(self, work, uid, stamp, token):
        user = self.identity.authorize_credentials(work.credentials,uid,stamp,token)
        if user['role'] != 'admin':
            raise AccountError('forbidden','Administrator required')

    def read(self, uid, stamp, token, query):
        with self.work() as work:
            self.authorize(work,uid,stamp,token)
            days = query.get('days','90')
            if set(query)-{'days'} or not isinstance(days,str) or not re.fullmatch('[0-9]{1,4}',days) or not 7 <= int(days) <= 3650:
                raise ProjectError('invalid','Expected days between 7 and 3650')
            days = int(days)
            cutoff = int(self.clock())-days*86400
            rows, more = work.retention.candidates(cutoff)
            return dict(success=True,days=days,cutoff=cutoff,revision=digest([days,cutoff,rows]),
                        jobs=rows,count=len(rows),has_more=more)

    def apply(self, uid, stamp, token, command):
        with self.work(write=True) as work:
            self.authorize(work,uid,stamp,token)
            if (not isinstance(command,dict) or set(command) != {'operation_id','days','cutoff','revision'}
                    or type(command['days']) is not int or not 7 <= command['days'] <= 3650
                    or type(command['cutoff']) is not int or not -(1<<53)+1 <= command['cutoff'] < (1<<53)
                    or not isinstance(command['operation_id'],str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}',command['operation_id'])
                    or not isinstance(command['revision'],str) or not re.fullmatch('[a-f0-9]{64}',command['revision'])):
                raise ProjectError('invalid','Expected operation_id, days, cutoff and scope revision')
            identity, fingerprint = command['operation_id'], digest(command)
            previous = work.retention.receipt(identity)
            if previous:
                if (previous['actor_id'],previous['request_hash']) != (uid,fingerprint):
                    raise ProjectError('conflict','Operation identity already used')
                return previous['result'] | {'replayed':True}
            now = self.clock()
            if command['cutoff'] > int(now)-command['days']*86400:
                raise ProjectError('invalid','Cutoff cannot compact jobs newer than the retention period')
            rows, _ = work.retention.candidates(command['cutoff'])
            if digest([command['days'],command['cutoff'],rows]) != command['revision']:
                raise ProjectError('conflict','Retention scope changed; review it before a new command')
            affected = work.retention.hint_jobs([row['id'] for row in rows])
            for row in rows:
                work.retention.compact(row['id'],now)
            result = dict(success=True,operation_id=identity,days=command['days'],cutoff=command['cutoff'],
                          revision=command['revision'],job_ids=[row['id'] for row in rows],
                          count=len(rows),compacted_at=now,replayed=False)
            work.retention.save(identity,uid,fingerprint,result)
            work.commit()
        notify_projects(self.changed, affected)
        return result
