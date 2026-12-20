"""Atomic settings and receipts for restrictive account/project module ceilings."""

import json
from hashlib import sha256

from scriptneko.domain.module_access import (
    MODULES, PROJECT_MODULES, decode_modules, project_modules,
)
from scriptneko.services.edits import EditError
from .accounts import AccountsRepository
from .projects import ProjectsRepository
from .sqlite import UnitOfWork


class ModuleAccessRepository:
    def __init__(self, connection):
        self.conn = connection

    def snapshot(self, kind, subject, *, metadata=None):
        if kind == 'account':
            row = self.conn.execute(
                'SELECT revision,modules FROM account_module_access WHERE user_id=?',
                (subject,),
            ).fetchone()
            modules = decode_modules(row['modules'] if row else None)
        else:
            row = self.conn.execute(
                'SELECT revision,modules FROM project_module_access WHERE project_id=?',
                (subject,),
            ).fetchone()
            if row and decode_modules(row['modules'], PROJECT_MODULES) is None:
                raise EditError('unavailable', 'Stored module settings are invalid')
            modules = project_modules(self.conn, subject, metadata=metadata)
        if modules is None:
            raise EditError('unavailable', 'Stored module settings are invalid')
        # The legacy chat/graphics controls also invalidate this revision. Keep
        # the opaque integer within JavaScript's exact 52-bit integer range.
        content = json.dumps([kind, subject, row['revision'] if row else 0, modules],
                             sort_keys=True, separators=(',', ':')).encode()
        revision = int.from_bytes(sha256(content).digest()[:7], 'big') & ((1 << 52) - 1)
        return dict(success=True, kind=kind, subject_id=subject,
                    revision=revision, modules={name: modules[name] for name in MODULES})

    def update(self, kind, subject, modules):
        if kind == 'account':
            table, key, names = 'account_module_access', 'user_id', MODULES
        else:
            table, key, names = 'project_module_access', 'project_id', PROJECT_MODULES
        stored = json.dumps({name: modules[name] for name in names},
                            sort_keys=True, separators=(',', ':'))
        row = self.conn.execute(f'SELECT revision FROM {table} WHERE {key}=?',
                                (subject,)).fetchone()
        if row and row[0] >= (1 << 63) - 1:
            raise EditError('unavailable', 'Module settings revision is exhausted')
        self.conn.execute(
            f'''INSERT INTO {table}({key},revision,modules) VALUES (?,1,?)
                ON CONFLICT({key}) DO UPDATE SET revision=revision+1,modules=excluded.modules''',
            (subject, stored),
        )

    def receipt(self, actor, operation):
        row = self.conn.execute(
            'SELECT fingerprint,result FROM module_access_operations WHERE actor_id=? AND operation_id=?',
            (actor, operation),
        ).fetchone()
        return dict(fingerprint=row['fingerprint'], result=json.loads(row['result'])) if row else None

    def record(self, actor, operation, fingerprint, result):
        self.conn.execute('INSERT INTO module_access_operations VALUES (?,?,?,?)',
                          (actor, operation, fingerprint,
                           json.dumps(result, sort_keys=True, separators=(',', ':'))))


class ModuleAccessWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.accounts = AccountsRepository(self.connection)
        self.projects = ProjectsRepository(self.connection)
        self.module_access = ModuleAccessRepository(self.connection)
        return self

