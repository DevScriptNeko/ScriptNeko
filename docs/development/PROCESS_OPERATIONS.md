# ProcessOperations/v1 — Process restart

M04ak.1. [OpenAPI](../../schemas/process-operations.openapi.json),
[ADR 0041](../adr/0041-process-restart-identity.md).

## Contract

GET `/api/v1/operations/process` requires a current administrator session.
It returns `instance_id` (32 lowercase hex digits), `ready`, `restart_available`
and `restart: null | {operation_id, state}`. The identifier is generated
when RuntimeProcessControl is created for each application instance;
it is neither a PID nor the installation's durable server_id. Readiness checks the database and
queue-supervisor work freshness using the existing diagnostic report,
and excludes a stopping runtime. This is a current observation, not a guarantee
of uninterrupted availability.

POST `/api/v1/operations/restart` additionally requires same-origin and CSRF.
It accepts exactly `{instance_id, operation_id}`; the operation identifier
has 16–128 ASCII letters, digits, `_` or `-`. No query; body up to 2 KiB.

```js
const process = await scriptNekoApi.request('/api/v1/operations/process');
const command = {
  instance_id: process.instance_id,
  operation_id: scriptNekoApi.operationId()
};
// Before sending, persist the complete command in validated installation/account scope.
// Host process-client.js persists it and blocks transport if persistence fails.
const receipt = await scriptNekoApi.request('/api/v1/operations/restart', {
  method: 'POST', json: command
});
// receipt.success means operation-state read, not restart completion.
// receipt.state: accepted | failed; receipt.replayed: boolean.
// Completion: GET process has a different instance_id and ready === true.
```

Responses are `no-store` and do not change cookies. 400 means an invalid contract,
401 an invalid session, 403 missing role/CSRF/origin, 409 a different instance, occupied
operation or external supervisor without HTTP-restart support, 413 size,
and 503 unavailable state. Launcher errors return only `failed` state;
the log has a fixed `process_restart_failed` event without exception text.

## Ownership and ordering

`services/process_operations.py` authorizes through the shared current-credentials
policy. On POST, a SQLite writer reservation orders role/session
revocation relative to scheduling. No SQLite data changes. The ProcessControl port
has `read()` and `restart(instance_id, operation_id, actor_id)`.

`adapters/process_control.py` owns the instance and a single in-memory
acknowledgement under RLock. The same actor and command reads the receipt
without scheduling another restart. Another command/actor yields 409. After failure, the scheduler
is not called again—it may be unknown whether work was already
scheduled; old-runtime resources may be partially closed. Launcher/supervisor
intervention is required. The receipt is not database history.

SourceRestartScheduler is connected only by the source CLI launcher.
In a thread, after 0.8 s it calls runtime.close, close_server, then os.execv
with the existing executable/argv. The thread is non-daemon; the CLI waits for it
before final cleanup, including when closing the listener has ended the server
loop. On Windows, arguments are CRT-quoted so paths containing
spaces do not change argv. No additional shell is started.
The HTTP layer does not manage the OS process.
Injected spawn/pause/execute allow ordering tests without actual
shutdown. An external host/WSGI defaults to restart_available=false;
it can connect its own scheduler through install_scheduler, which should
schedule work quickly and report later failure by callback.
A scheduler should not synchronously wait for current requests to finish.

One command suffices for an instance's lifetime. A new process has another ID
and rejects every retry addressed to its predecessor.
We neither transfer receipts through files/DB nor restart based only on
an idempotency key. There is no distributed coordination of multiple processes behind a proxy;
the installation model remains one runtime and DataDirectoryLock.

## Client

`static/process-client.js` has a DOM-independent controller with injected
API, clock, sleep, storage and scope. `run()` shares one promise on
double invocation. K06d persists the intent through `scoped-draft-store.js`, under
`scriptneko:process-restart:v1:<JSON installation/account>` from `browser-scope.js`.
The `{version:1,scope,records}` envelope contains `restart:{kind:'process-restart',
command:{instance_id,operation_id}}`. Every explicit retry compares and persists
the exact command before POST. Quota failure retains the intent in memory; a damaged,
unrelated or externally changed record remains untouched
and blocks transport. Missing/invalid storage blocks publication.
Data contains neither a password nor session token. Historical `scriptneko-restart:*`
is neither read normally nor adopted automatically.

The client first reads the process; if the stored intent addresses an old instance
and a new one is ready, it finishes without POST. If the new instance is not ready,
it only observes it. If the old one still runs, explicit retry sends the identical
command. It does not automatically retry POST after network or ACK errors.
Receipts are checked for identifiers, success, state and replayed.

Polling is sequential (500 ms intervals), up to 90 s overall; each request takes
at most 5 s and no longer than the remaining time. HTTP errors, invalid
responses and an old process that remains healthy do not extend the deadline. 401/403 ends
the wait; it does not automatically keep an expired session alive. Failed state is
an explicit error. After timeout, the intent remains and “Check restart”
resolves the previous operation. Closing the modal does not start another loop.
Reload interrupts the previous controller; the intent survives in tab storage.

Only a different ID and readiness trigger page refresh. An external restart
during this interval also satisfies the condition; we do not claim it was caused
by our command. Changing port/origin requires manually opening the new address;
the client neither guesses URLs, bypasses login nor treats HTTP 200 from
the old dashboard alone as success. A background tab can delay the UI
according to browser timer limitations.

## Migration and tests

`/admin/restart` and the `scriptneko_restart` extension were removed without aliases.
Existing public `/healthz` and administrator support remain. Clients and hosts
should use the contract above; no data migration is required. Retained
CLI arguments take precedence over configuration on the next start.

`test_process_operations.py`: local/team, ACL/CSRF, readiness/schema,
revocation between HTTP entry and publication, lost ACK, concurrency, fake
launcher/shutdown/exec and no private exceptions. `test_process_client.cjs`:
controlled clock, timeout including HTTP errors, a new unready process,
retry/double submit/storage, owner/nested-command validation, quota before
POST and during acknowledgement deletion, and identical retry after reload.
`test_process_operations_ui.cjs` and
`test_project_list_ui.cjs`: UI with a process mock, errors, lost ACK,
reload, mobile/light/dark. They do not restart the owner's server.

Actual Windows restart, including paths with spaces, has separate acceptance in
[R02_RESTART_RESULTS](R02_RESTART_RESULTS.md). Linux, a clean Windows account
and an external supervisor remain environmental E10/E11.1 gates. Diagnostic reads/clearing
were completed in M04ak.2: [TRANSLATION_DIAGNOSTICS](TRANSLATION_DIAGNOSTICS.md).
M06.6 adds exclusive Windows port binding and a listener restart test
after HTTP termination; this does not replace acceptance of the complete os.execv flow.
