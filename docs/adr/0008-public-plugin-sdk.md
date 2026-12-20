# ADR 0008: Trusted extensions and public host services

## Current reading — 2026-10-27

The trusted-extension and explicit host-service boundaries remain. Current
manifests use API 2 and `scriptneko.sdk.contracts` declares SDK 2.21.0. The API 1,
SDK 1.1 and import-alias discussion below records the original E07 decision and
its subsequent migration; it does not promise current API 1 compatibility.
Use the current [plugin SDK contract](../development/PLUGIN_SDK.md) when writing
an extension.

Status: accepted, E07, 13.09.2026.

M05c.2a update, 29.09.2026: following the owner's decision to remove superseded
entry points, the plugin_api import alias was withdrawn. The only public Python
entry point remains scriptneko.sdk. Classes, signatures and the API 1 manifest
are unchanged; see the [migration guide](../development/PLUGIN_SDK.md#author-migration-from-api-10).
The reference to an alias in the original decision below is historical.

## Decision

API 1 is preserved. SDK 1.1 has the public scriptneko.sdk package, with the former
plugin_api acting as a class alias. Plugins register capabilities and declare
services; the host binds the current actor/project/request and rechecks access.
Writes go to EditService, and job controls use the existing queue. The Flask
application and DB connection are not exposed as public plugin APIs.

Formats register lazily under plugin_id:format. Discovery does not execute code;
a parser failure affects its format. Validators block writes even on an
implementation error, while post-write observers have independent retries.
Callbacks are synchronous, potentially concurrent and cooperatively cancellable.
Cleanup waits for admitted calls; start may recur after re-enabling.

Plugin state is a separate versioned JSON resource in SQLite per plugin,
automatically partitioned by project. All scopes migrate atomically. Config
and data have independent versions and commits; no fictitious transaction joins
SQLite and config.json. After interruption, continue the missing migration.
Installation rollback requires a consistent backup of both resources and code.

Plugins remain trusted code inside the host process; libraries share its venv.
Service declarations protect correct SDK use, not a sandbox. Exact dependency
versions are checked and never installed automatically. Cloudflared has a pinned
release and SHA-256 checksums, also checked for cached files before execution.

## Consequences

New authors can add a provider, format and panel without private imports or host
changes. Exact dependencies require a coordinated lock update. Malicious plugins
are not isolated, and publication does not automatically establish trust.
There is no exactly-once guarantee for Discord/model APIs or forced thread
termination. The local Luna client has its own versioned device contract; the
full native-interface rebuild remains E09.
