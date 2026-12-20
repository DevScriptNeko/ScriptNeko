"""Parameter-bound OAuth repository using the existing installation writer lock."""

import json
from .sqlite import UnitOfWork
from .self_account import CredentialsRepository
from .sessions import SessionsRepository
from .projects import ProjectsRepository


def record(row):
    return dict(row) if row else None


class McpOAuthRepository:
    def __init__(self, connection):
        self.conn = connection

    def client(self, client_id):
        row = self.conn.execute('SELECT metadata,fetched_at FROM mcp_oauth_clients WHERE client_id=?', (client_id,)).fetchone()
        return (json.loads(row['metadata']), row['fetched_at']) if row else None

    def cache_client(self, client_id, metadata, now):
        self.conn.execute('''INSERT INTO mcp_oauth_clients(client_id,metadata,fetched_at) VALUES (?,?,?)
            ON CONFLICT(client_id) DO UPDATE SET metadata=excluded.metadata,fetched_at=excluded.fetched_at''',
                          (client_id, json.dumps(metadata, ensure_ascii=False), now))

    def request(self, key):
        return record(self.conn.execute('SELECT * FROM mcp_oauth_requests WHERE request_hash=?', (key,)).fetchone())

    def create_request(self, values):
        self.conn.execute('''INSERT INTO mcp_oauth_requests
            (request_hash,client_id,client_name,redirect_uri,resource,issuer,epoch,state,challenge,
             user_id,stamp,session_hash,expires_at,scope) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', tuple(values))

    def login_request(self, key):
        row = record(self.conn.execute('SELECT * FROM mcp_oauth_login_requests WHERE request_hash=?', (key,)).fetchone())
        if row:
            row['parameters'] = json.loads(row['parameters'])
        return row

    def login_request_count(self, now):
        return self.conn.execute('SELECT COUNT(*) FROM mcp_oauth_login_requests WHERE consumed=0 AND expires_at>?', (now,)).fetchone()[0]

    def create_login_request(self, key, parameters, epoch, expires):
        self.conn.execute('''INSERT INTO mcp_oauth_login_requests(request_hash,parameters,epoch,expires_at)
            VALUES (?,?,?,?)''', (key, json.dumps(parameters, ensure_ascii=False), epoch, expires))

    def consume_login_request(self, key):
        return self.conn.execute('''UPDATE mcp_oauth_login_requests SET consumed=1
            WHERE request_hash=? AND consumed=0''', (key,)).rowcount == 1

    def consume_request(self, key):
        return self.conn.execute('UPDATE mcp_oauth_requests SET consumed=1 WHERE request_hash=? AND consumed=0', (key,)).rowcount == 1

    def create_grant(self, values, project_ids):
        self.conn.execute('''INSERT INTO mcp_oauth_grants
            (id,user_id,client_id,client_name,issuer,resource,epoch,stamp,created_at,expires_at,scope)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)''', tuple(values))
        self.conn.executemany('INSERT INTO mcp_oauth_grant_projects(grant_id,project_id) VALUES (?,?)',
                              ((values[0], project_id) for project_id in project_ids))

    def grant(self, grant_id):
        return record(self.conn.execute('SELECT * FROM mcp_oauth_grants WHERE id=?', (grant_id,)).fetchone())

    def projects(self, grant_id):
        return tuple(row['project_id'] for row in self.conn.execute(
            'SELECT project_id FROM mcp_oauth_grant_projects WHERE grant_id=? ORDER BY project_id', (grant_id,)))

    def create_code(self, code_hash, grant_id, redirect_uri, challenge, expires_at):
        self.conn.execute('''INSERT INTO mcp_oauth_codes(code_hash,grant_id,redirect_uri,challenge,expires_at)
            VALUES (?,?,?,?,?)''', (code_hash, grant_id, redirect_uri, challenge, expires_at))

    def code(self, key):
        return record(self.conn.execute('SELECT * FROM mcp_oauth_codes WHERE code_hash=?', (key,)).fetchone())

    def consume_code(self, key):
        return self.conn.execute('UPDATE mcp_oauth_codes SET consumed=1 WHERE code_hash=? AND consumed=0', (key,)).rowcount == 1

    def create_token(self, key, grant_id, kind, expires_at, scope):
        self.conn.execute('INSERT INTO mcp_oauth_tokens(token_hash,grant_id,kind,expires_at,scope) VALUES (?,?,?,?,?)',
                          (key, grant_id, kind, expires_at, scope))

    def token(self, key):
        return record(self.conn.execute('SELECT * FROM mcp_oauth_tokens WHERE token_hash=?', (key,)).fetchone())

    def consume_refresh(self, key):
        return self.conn.execute("UPDATE mcp_oauth_tokens SET consumed=1 WHERE token_hash=? AND kind='refresh' AND consumed=0", (key,)).rowcount == 1

    def revoke(self, grant_id):
        self.conn.execute('UPDATE mcp_oauth_grants SET revoked=1 WHERE id=?', (grant_id,))

    def connections(self, user_id, now):
        return [dict(row) for row in self.conn.execute('''SELECT * FROM mcp_oauth_grants
            WHERE user_id=? AND revoked=0 AND expires_at>? ORDER BY created_at DESC,id LIMIT 100''', (user_id, now))]

    def available_projects(self, user, limit, offset, query):
        where, args = 'p.metadata IS NOT NULL', []
        if user['role'] != 'admin':
            where += ' AND EXISTS (SELECT 1 FROM translator_project_access a WHERE a.user_id=? AND a.project_id=p.id)'
            args.append(user['id'])
        if query:
            where += " AND (p.folder LIKE ? ESCAPE '\\' OR json_extract(p.metadata,'$.name') LIKE ? ESCAPE '\\')"
            literal = '%' + query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            args.extend((literal, literal))
        total = self.conn.execute('SELECT COUNT(*) FROM projects p WHERE ' + where, args).fetchone()[0]
        rows = self.conn.execute("SELECT p.id,p.folder,json_extract(p.metadata,'$.name') AS name FROM projects p WHERE "
            + where + ' ORDER BY p.folder,p.id LIMIT ? OFFSET ?', (*args, limit, offset))
        return [dict(id=row['id'], name=row['name'] or row['folder']) for row in rows], total

    def counts(self, user_id, now):
        requests = self.conn.execute('''SELECT COUNT(*),COALESCE(SUM(user_id=?),0)
            FROM mcp_oauth_requests WHERE consumed=0 AND expires_at>?''', (user_id, now)).fetchone()
        grants = self.conn.execute('''SELECT COUNT(*),COALESCE(SUM(user_id=?),0)
            FROM mcp_oauth_grants WHERE revoked=0 AND expires_at>?''', (user_id, now)).fetchone()
        return dict(requests=requests[0], user_requests=requests[1], grants=grants[0], user_grants=grants[1])

    def token_counts(self, grant_id):
        total = self.conn.execute('SELECT COUNT(*) FROM mcp_oauth_tokens').fetchone()[0]
        local = self.conn.execute('SELECT COUNT(*) FROM mcp_oauth_tokens WHERE grant_id=?', (grant_id,)).fetchone()[0]
        return total, local

    def prune_access(self, now):
        self.conn.execute("DELETE FROM mcp_oauth_tokens WHERE token_hash IN (SELECT token_hash FROM mcp_oauth_tokens WHERE kind='access' AND expires_at<=? LIMIT 100)", (now,))

    def prune(self, now, epoch):
        # Keep consumed refresh tombstones until the grant expires so replay
        # detection can revoke the family. One grant is one refresh family.
        self.conn.execute('''UPDATE mcp_oauth_grants SET revoked=1 WHERE id IN
            (SELECT id FROM mcp_oauth_grants WHERE epoch<>? AND revoked=0 LIMIT 100)''', (epoch,))
        for statement in (
            'DELETE FROM mcp_oauth_login_requests WHERE request_hash IN (SELECT request_hash FROM mcp_oauth_login_requests WHERE expires_at<=? LIMIT 100)',
            'DELETE FROM mcp_oauth_requests WHERE request_hash IN (SELECT request_hash FROM mcp_oauth_requests WHERE expires_at<=? LIMIT 100)',
            'DELETE FROM mcp_oauth_codes WHERE code_hash IN (SELECT code_hash FROM mcp_oauth_codes WHERE expires_at<=? LIMIT 100)',
            'DELETE FROM mcp_oauth_grants WHERE id IN (SELECT id FROM mcp_oauth_grants WHERE expires_at<=? OR revoked=1 LIMIT 100)',
        ):
            self.conn.execute(statement, (now,))
        self.prune_access(now)


class McpOAuthWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.oauth = McpOAuthRepository(self.connection)
        self.credentials = CredentialsRepository(self.connection)
        self.sessions = SessionsRepository(self.connection)
        self.projects = ProjectsRepository(self.connection)
        return self
