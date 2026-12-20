"""OAuth state in the installation database; no raw capability is persisted."""


def mcp_oauth(conn, projects_file=None):
    statements = (
        '''CREATE TABLE mcp_oauth_clients (
            client_id TEXT PRIMARY KEY, metadata TEXT NOT NULL, fetched_at REAL NOT NULL)''',
        '''CREATE TABLE mcp_oauth_login_requests (
            request_hash TEXT PRIMARY KEY, parameters TEXT NOT NULL, epoch TEXT NOT NULL,
            expires_at REAL NOT NULL, consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1)))''',
        '''CREATE TABLE mcp_oauth_requests (
            request_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, client_name TEXT NOT NULL,
            redirect_uri TEXT NOT NULL, resource TEXT NOT NULL, issuer TEXT NOT NULL,
            epoch TEXT NOT NULL, state TEXT NOT NULL, challenge TEXT NOT NULL,
            user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
            stamp TEXT NOT NULL, session_hash TEXT NOT NULL, expires_at REAL NOT NULL,
            consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1)))''',
        '''CREATE TABLE mcp_oauth_grants (
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
            client_id TEXT NOT NULL, client_name TEXT NOT NULL, issuer TEXT NOT NULL,
            resource TEXT NOT NULL, epoch TEXT NOT NULL, stamp TEXT NOT NULL,
            created_at REAL NOT NULL, expires_at REAL NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)))''',
        '''CREATE TABLE mcp_oauth_grant_projects (
            grant_id TEXT NOT NULL REFERENCES mcp_oauth_grants(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            PRIMARY KEY(grant_id,project_id))''',
        '''CREATE TABLE mcp_oauth_codes (
            code_hash TEXT PRIMARY KEY,
            grant_id TEXT NOT NULL REFERENCES mcp_oauth_grants(id) ON DELETE CASCADE,
            redirect_uri TEXT NOT NULL, challenge TEXT NOT NULL, expires_at REAL NOT NULL,
            consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1)))''',
        '''CREATE TABLE mcp_oauth_tokens (
            token_hash TEXT PRIMARY KEY,
            grant_id TEXT NOT NULL REFERENCES mcp_oauth_grants(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK(kind IN ('access','refresh')),
            expires_at REAL NOT NULL, consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1)))''',
        'CREATE INDEX mcp_oauth_grants_user ON mcp_oauth_grants(user_id,created_at,id)',
        'CREATE INDEX mcp_oauth_requests_expiry ON mcp_oauth_requests(expires_at)',
        'CREATE INDEX mcp_oauth_login_requests_expiry ON mcp_oauth_login_requests(expires_at)',
        'CREATE INDEX mcp_oauth_tokens_grant ON mcp_oauth_tokens(grant_id)',
        'CREATE INDEX mcp_oauth_codes_expiry ON mcp_oauth_codes(expires_at)',
    )
    for statement in statements:
        conn.execute(statement)


def mcp_oauth_scopes(conn, projects_file=None):
    """Existing grants and in-flight tokens keep their original read authority."""
    for table in ('mcp_oauth_requests', 'mcp_oauth_grants', 'mcp_oauth_tokens'):
        conn.execute(f"""ALTER TABLE {table} ADD COLUMN scope TEXT NOT NULL
            DEFAULT 'scriptneko:read'
            CHECK(scope IN ('scriptneko:read','scriptneko:read scriptneko:write'))""")
