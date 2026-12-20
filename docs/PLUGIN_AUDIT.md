# Plugin system review — 10 September 2026

Historical English summary prepared on 26 October 2026. Original entry `docs/PLUGIN_AUDIT.md` is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `648860ec276164337e54e89064a4ac610c94d2c58dc924772b7608851e5c2f8d`. This is a dated record, not new acceptance.

The review covered registry, manifests, Python/JavaScript SDK, bundled plugins, provider integration, configuration and authorization. It addressed concurrency, lifecycle and contract enforcement in the then-current API 1; it did not certify arbitrary third-party code.

Recorded fixes included per-plugin locks with only short global config publication; active-call tracking and deferred cleanup; current activation checks; setup/import rollback; separate manager import namespaces; isolated cleanup/observer failures; copied settings/events; rejection of async/generator callbacks; one manifest schema; safe exception diagnostics; strict finite JSON; transactional browser registration and disposal of panels/listeners/fetch waiting.

The review retained explicit action permissions/project existence, public-asset allowlists, secret redaction, no provider fallback after failure and complete-batch response validation.

## Historical verification

The record reports 60 Python tests, seven Node SDK tests, six manifest setup/cleanup validations and headless Edge checks at 390 px dark/1280 px light. No paid API, real tunnel or production-data writes occurred. ResourceWarning messages from then-existing unclosed SQLite connections were retained; passing assertions did not establish correct connection lifecycle everywhere. The active server was not restarted. A control login command was rejected with “blocked by policy”, so live acceptance was not claimed.

## Boundaries and later contracts

Plugins remained trusted process/page code, not sandboxed. The host assumed one process; arbitrary callback termination/side-effect rollback and exactly-once delivery were not promised. At that date editor hooks and migration support had narrower scope. Those historical limitations must not override current [API 2/SDK 2.21](PLUGINS.md), [public services](development/PLUGIN_SDK.md) and [distribution](development/PLUGIN_DISTRIBUTION.md).

The original contains all commands, evidence paths, findings and references to JSON Schema, OWASP CSRF guidance and PyPA entry points. Current validators are `tools/check_plugins.py`, its deliberate `--load` mode, schema/SDK tests and the complete Workbench example.
