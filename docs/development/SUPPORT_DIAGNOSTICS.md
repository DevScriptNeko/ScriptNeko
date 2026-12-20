# Support diagnostics

The **Global settings → Diagnostics** tab creates an installation report for an
administrator to review and manually share. It never sends a report to a third
party. It is independent of project export and translation exchange history.

## Evidence collected

The default, local checks collect Python/OS/package versions, exact migration
ledger agreement, SQLite `quick_check(1)` and foreign-key verification, worker
health, bounded queue/outbox counts, plugin IDs/versions/capabilities/enabled
states, and a write/delete probe in the installation-owned diagnostic directory.
Deployment flags record whether AI chat is enabled and whether the team and
assistant worker modules were constructed. These booleans do not certify a
particular model call or reveal private conversation counts/content. Fixed
team/assistant worker error event identifiers are included in the bounded log.
Database checks are read-only and have a three-second SQLite progress deadline.
The safe temporary probe never writes into project directories.

The port check is optional and connects only to the configured application port
on loopback with a two-second timeout. It does not scan ports, resolve arbitrary
hosts, inspect router settings or prove public connectivity. External HTTPS,
Cloudflare, firewall and NAT availability are explicitly **unknown**, requiring
observation from an external client.

Only fixed, allowlisted error event identifiers emitted after module startup are
retained: at most 50 events, younger than an hour. Arbitrary messages, exception
details, stack traces and historical log files are never copied.

## Optional provider check and cost

The provider picker discovers active plugins with `translation` capability.
Both the optional translation checkbox and explicit cost checkbox must be set.
The check calls the existing plugin SDK once, without automatic retries, using
a synthetic `Hello.` and a canonical English-to-Polish translation contract.
User-authored global/project prompts and all game context are replaced with
host default instructions. No dialogue, character, glossary or chat content is
sent. The result records format success, bounded latency and reported token
count, never the request, response or credentials. Success does not certify
translation quality or support for every language.

The diagnostic invocation is installation-scoped (`project_id=None`). A provider
that requires a project's host services may reject this test; that does not
prove its ordinary project translation is broken. Use an explicitly requested
real-project preview when project-specific behavior needs investigation.

A single runtime-owned worker is admitted; there is no job backlog. Closing an
HTTP request does not release its capacity. The provider receives a 30-second
timeout and cooperative shutdown cancellation; trusted plugin code cannot be
forcibly preempted in-process, so application shutdown still owns unfinished
workers. Plugin transport behavior remains that of the installed provider.

## Authorization, receipts and retention

Every endpoint verifies current session credentials and administrator role before
parsing request bodies. Reservation authorizes again inside its database writer;
the worker rechecks authorization before collecting evidence. Ordinary users,
guests and stale sessions cannot inspect another administrator's reports.

Migration 53 adds `support_diagnostic_reports`, an installation-private table.
Stable actor/operation IDs and a fingerprint are committed before worker
admission. Lost responses can be retried with the exact same command without
another paid call. A conflicting command under the same ID is rejected.
On startup, unfinished records become `interrupted` and are never rerun.

Report contents expire after an hour and are scrubbed on the next diagnostic
request or application startup. Expired paid operations retain only their
receipt metadata and reject replay; expired passive reports are deleted. A new
paid test always needs a new explicitly confirmed command. Limits are 20 live
reports and 200 creations per rolling 24 hours. Project ZIP export excludes
diagnostic records. Browser command intent is scoped to installation and account
in session storage; uncertain outcomes never cause automatic POST retries.

The ZIP contains exactly `report.json` and `README.txt`. Evidence is constructed
from an allowlist, with a final defence-in-depth secret and pattern mask. It
contains no API keys, passwords, cookies, full addresses, account identifiers,
paths, DB files, raw logs, prompts or game/chat text. Review the preview before
sharing it: plugin identities, versions and queue totals are still installation
metadata. Public MCP URLs are represented only by a configured boolean.

## HTTP contract

All routes are under `/api/v1/operations/support`. They require a current admin
session; POST also requires the ordinary same-origin CSRF token. Bodies are
limited to 16 KiB and unknown fields/query parameters are rejected.

| Method | Path | Behavior |
|---|---|---|
| GET | base | Discovered providers and limits; performs no test |
| POST | `/reports` | Reserve an explicitly requested report, return 202 |
| GET | `/reports/{report_id}` | Private progress/redacted preview |
| GET | `/reports/{report_id}/download` | Download the reviewed ZIP |

POST body:

```json
{"operation_id":"stable-random-operation-id",
 "checks":{"local_port":false,"translation":false},
 "provider":"","confirm_cost":false}
```

When `translation` is true, a discovered provider ID and `confirm_cost:true` are
required. They must be empty/false otherwise. See
`schemas/support-diagnostics.openapi.json` for the canonical response contract.

## Verification plan

Focused tests use isolated databases and fake SDK responses only:

1. Current admin/session checks precede invalid or oversized JSON.
2. Report owner, CSRF, unknown fields/query and response cache boundaries.
3. Default reports make no socket/provider calls; optional local checks use only
   fixed loopback and configured port.
4. Mandatory cost confirmation, active provider discovery, synthetic canonical
   requests, malformed/large replies and sanitized provider errors.
5. Stable operation deduplication, conflicting fingerprint rejection, bounded
   admission, lost ACK/restart/TTL handling without duplicate paid dispatch.
6. Read-only migration/integrity/FK checks; malformed ledger and redirected
   diagnostic directory fail safely.
7. ZIP allowlist, key/prompt/path/IP masks and absence of raw logs/account data.
8. Client intent persistence, no automatic paid retry, malformed response
   rejection, completed-preview rendering and desktop/mobile layout.

No real paid provider is invoked by the automated suite.

## Results — 2026-10-12

The module passed 22 focused Python scenarios (21 together, then the newly added
strict OpenAPI success-response validation), eight JavaScript client tests and
three Chromium acceptance tests. Python checks ran on the isolated Windows
application fixture; no test used a real project or provider key.

Browser acceptance exercised the real private passive report and ZIP download
at 1440 px and 390 px, with screenshots inspected in light and dark themes. The
paid-check test intercepted the network command with a synthetic receipt,
verified the separate cost checkbox, reloaded after a lost acknowledgement and
confirmed that only explicit retry submitted the identical operation. No billable
provider request was issued.

Evidence: `.artifacts/support-diagnostics-tests-final.log` (21 scenarios), the
focused `test_openapi_success_responses_match_the_canonical_contract` run,
`.artifacts/support-diagnostics-ui-final.log`,
`.artifacts/support-diagnostics-ui-results.json` and desktop/mobile screenshots
inside `.artifacts/support-diagnostics-ui/`. Ruff found no issues in the module's
Python implementation or tests.

The final peer audit added deployment/module availability flags and the two
allowlisted AI worker error codes. Its metadata/privacy case and the strict
OpenAPI response case passed together in
`.artifacts/support-diagnostics-peer-audit-tests.log` (two cases, one new;
23 unique Python scenarios across the module verification).
