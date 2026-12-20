# Remote MCP OAuth contract

ScriptNeko uses its existing accounts, browser login and installation database
to authorize a public HTTPS MCP endpoint. OAuth is a separate namespace from
browser cookies, guest capabilities and native device credentials. MCP grants
allow read access to explicitly selected projects. A client may additionally
request `scriptneko:write`; edits require a separate, initially unchecked user
consent. Grants never authorize global configuration, exports/imports, AI
billing, process launch or account administration.

## Composition and layers

`McpOAuthService(work_factory, settings_getter, client_metadata_fetcher, clock)`
contains the state machine without Flask/SDK/SQL. `McpOAuthWork` uses the existing
SQLite `UnitOfWork` and writer boundary, with OAuth, credentials, sessions and
project repositories. Migration 47 creates only OAuth state in the installation
DB, atomically and append-only. Migration 48 adds constrained scopes to requests,
grants and tokens. Existing rows retain `scriptneko:read`; installing write
support never upgrades an old connection. `adapters.http.mcp_oauth.install(app, service)`
registers protocol, browser consent and own-account adapters. Body limits must
be registered before browser security callbacks parse forms.

The injected settings getter returns a detached dictionary with `enabled`,
`public_url`, `epoch`, `allowed_redirect_uris` and
`allowed_client_metadata_urls`. Issuer is the canonical configured HTTPS origin;
resource is `issuer + '/mcp'`. Neither is derived from Host/forwarding headers.
The epoch is installation-owned and rotates on any MCP policy change.

Settings publication and OAuth writes take the shared database writer boundary
before reading configuration under its lock. OAuth never holds the config lock
while opening a database write transaction. Every result checks the epoch again
before publication. Old grants/codes/tokens fail closed after an epoch change.

## Client identity and SSRF boundary

Only exact administrator-approved CIMD URLs are fetched. Client ID must equal
the document URL, and a requested redirect must occur in both the document and
the administrator's exact redirect allowlist. Redirect matching has no wildcard,
normalization or fallback. No DCR endpoint is advertised.

The metadata downloader resolves the approved hostname, rejects any non-global
address (including mixed public/private DNS), connects to the inspected public
IP and validates TLS against the original hostname. It follows no redirects,
uses no environment proxy, rejects compressed/foreign media responses and caps
JSON at 64 KiB. Duplicate JSON members are rejected. A five-second watchdog
terminates SSL/response headers/body reads, including a slow byte trickle. The
OS DNS resolver itself may exceed that time; its late result cannot initiate a
connection after the deadline. This DNS availability limitation is not a claim
of a total five-second wall clock bound on the operating system's resolver.

Approved normalized metadata is cached for one hour. Its supported methods
must include `none`; a preferred `private_key_jwt` field does not override a
supported `none` intersection. Authorization requests freeze the validated
client name/redirect and protocol parameters; consent does not accept replacements.

## Consent, token state and authority

`/oauth/authorize` validates unique bounded parameters before redirecting to
the existing safe login flow. It requires code, S256, a 43-character base64url
challenge, exact resource and `scriptneko:read`, optionally together with
`scriptneko:write`. Unknown scopes, duplicates and write without read are rejected.
Browser consent is bound to the
current active account, password stamp, durable browser session and one-use
request ID. Existing browser CSRF/Origin/transport protections still apply.

Logged-out authorization uses a short server-side login continuation rather
than embedding potentially long OAuth state/redirect parameters in `next`.
Only approved client/redirect/resource/S256 parameters are stored, with a hashed
256-bit opaque continuation ID, ten-minute TTL and 2,000 pending installation
quota. `GET /oauth/authorize?request_id=<id>` resumes after the existing login,
requires current browser authority and consumes the continuation atomically
while creating a separate browser-bound consent request. Continuation itself
is no consent, project selection or account credential. Replay, expiry, epoch
changes, parameter replacement and concurrent resume fail closed. The global
login's 2,048-character safe-next validation remains unchanged.

The project selector pages/searches current account projects (50 per request).
No project is selected automatically, including for administrators. Final
consent rechecks all selected project permissions inside its write transaction.
Maximum 100 unique canonical project IDs can be granted. Denial and success
redirects include issuer and the unchanged client state. Unapproved redirects
receive local errors and are never followed.

When the client requests write access, consent exposes a separate unchecked
checkbox. Leaving it unchecked grants only read access. The browser cannot add
write when the immutable authorization request did not request it. This is one
scope decision for the explicitly selected projects; current domain permissions
still apply to every operation. Consent and connection management responses
include canonical scopes so users can inspect the granted authority.

Each request/code/access/refresh capability contains 256 random bits. Only
SHA-256 digests are stored. A code lasts two minutes and is consumed conditionally
inside the same write transaction that creates its access/refresh pair. PKCE
verifier (43–128 RFC 7636 characters), client, redirect, resource, epoch, grant
and current account stamp must all match. Concurrent exchange has one winner.

Access lasts at most 15 minutes. A grant and its refresh family last at most
30 days from consent. Refresh rotates atomically without expanding scope or
projects. A refresh may narrow a write connection to read. Both resulting tokens
persist the narrower scope, and their later refreshes cannot regain write without
new consent. A currently valid older write access token retains its existing
fifteen-minute lifetime unless the connection is revoked. Reusing a consumed
refresh token with the correct client/resource
revokes its whole grant/family and **commits that revocation before returning
invalid_grant**. Consumed refresh digests remain until grant expiry/revocation
so replay remains detectable. A lost refresh response requires new consent;
the service does not silently create another identity.

`verify_token(raw)` returns an immutable `Principal(user_id, client_id,
grant_id, project_ids, expires_at, resource, scopes)` or `None`. Only access tokens
qualify. `revalidate(principal)` returns the current narrowed Principal or
`None`; it checks expiry, current grant/epoch, active account/password stamp and
the intersection of consent with current project ACL. Tools revalidate before
their use case and after expensive work, before returning private content.

`authorize_in_work(work, principal, project_id, required_scope='scriptneko:write')`
validates mutations using the caller's existing writer transaction. A persistence
adapter attaches OAuth, credentials and project repositories to the same domain
work connection. The guard checks authority at transaction entry and immediately
before the canonical use case commits. It does not open a nested unit of work,
commit, issue SQL or bypass the domain service. It rechecks current account,
grant/epoch/resource, requested project, token expiry, current ACL and required
scope in both the principal and durable grant. Failed publication rolls back
the mutation and its operation receipt. Current configuration is read only after
the writer boundary is acquired, preserving the installation's lock order.

Revocation, disablement, password replacement/deactivation/deletion and project
permission removal stop further use. RFC 7009 revoke is client-bound and does
not disclose unknown/already-revoked tokens. Own-account connection management
accepts only current browser identity; foreign and missing grant IDs both 404.

## Endpoint policies and budgets

Protocol marker `mcp-protocol` applies only to exact discovery, authorize,
token/revoke and official `/mcp` routes. They require HTTPS and ignore browser
cookie identity; token/revoke use strict unique form parameters, never browser
CSRF. Consent and own-account routes retain current session and CSRF. Protocol
responses, consent and connections use no-store and no-referrer.

- OAuth query: at most 8 KiB; form/body: 32 KiB; each form parameter: 4,096 chars.
- Protocol: 120 requests/minute/actual peer, bounded to 2,048 rate buckets.
- Pending requests: 20/account, 2,000/installation; expiry: 10 minutes.
- Active grants: 100/account, 5,000/installation.
- Token rows: 10,000/grant, 250,000/installation; expired access/prior epoch
  and expired/revoked state cleanup uses bounded batches of 100 per operation.

These quotas are checked within the same write transaction as state creation.
Quota failures roll back consumption and return a controlled 429. Network/proxy
request limits and shared rate limiting remain deployment responsibilities;
in-process peer rate limiting is not a distributed rate limiter.

## Evidence

`tests/test_mcp_oauth.py` tests account/project browser flows, strict transport
and inputs, hash-only state, exact bindings, duplicate exchange races, refresh
reuse and persistent revocation, current ACL/password/epoch, quota rollback,
project search/paging and migration rollback/idempotence on disposable databases.
It also verifies separate write consent, durable scope narrowing, rejected
scope elevation, old read-grant preservation, and authorization rollback inside
the caller's own mutation transaction.
`tests/test_mcp_client_metadata.py` mocks every socket/response: no external
requests are performed. It exercises pinned TLS hostname, private/mixed DNS,
redirect/compression/size/media rejection and duplicate JSON keys.

Local tests establish those contracts, not an already completed public ChatGPT
connection. Public URL/callback configuration and external connector acceptance
must be verified on the actual installation after enabling HTTPS MCP.
