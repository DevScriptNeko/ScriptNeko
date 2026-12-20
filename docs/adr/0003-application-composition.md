# ADR 0003 — Application instances own their resources

## Current reading — 2026-10-27

The ownership decision remains in `bootstrap/factory.py` and `lifecycle.py`.
Descriptions of `LegacyWeb` and transitional proxies below record the E02
extraction stage; current composition installs explicit service adapters.
`runtime.start()` retains mandatory migrations and supervisor startup. It no
longer warms the dashboard by scanning every project before the listener;
the first authorized dashboard snapshot computes that projection. See
[BOOTSTRAP](../development/BOOTSTRAP.md) for the current startup stages.

Status: accepted, 11.09.2026.

## Context

Importing app.py initialized the database, directories, logs and managers. Tests
replaced global paths before importing it, while DB, editor and presence caches
were shared. Two applications could not be reliably built in one process.

## Decision

The public entry point is `scriptneko.create_app`. Dependencies are composed in
`src/scriptneko/bootstrap/factory.py`; `app.py` remains the compatibility launcher.
The factory creates configuration, plugin/theme registries, TemplateManager,
Socket.IO and `Runtime`. Importing a module creates none of these resources.

The runtime belongs to `app.extensions['scriptneko']`. It provides adapter
context, explicit start/close, executors and background work. The old HTTP
functions from app.py become instance methods of `LegacyWeb`, retaining
endpoint names and URLs. This is not the final domain split: E03/E04 will
extract services and repositories.

Adapters that previously used singletons have transitional `LocalProxy` objects.
Each proxy selects its runtime from the Flask app context or an explicit
ContextVar for work outside requests. It creates no hidden default application.
Workers receive their owner's context through RuntimeExecutor; they do not
inherit cookie/request context. New services must receive concrete dependencies
rather than introduce another service locator.

## Dependency direction

```text
launcher -> bootstrap -> legacy adapters and resources
adapters -> explicit runtime / settings contracts
settings -> standard library
future domain/services -> their own contracts, no Flask/SQLite/bootstrap
```

`tools/check_architecture.py` checks new src files and references to the launcher
and transports. Legacy-import exceptions apply only to factory/lifecycle; the
remaining old code has an explicit migration list in BOOTSTRAP.md.
AST checks are neither a sandbox nor a complete dynamic-import analyzer.

## Consequences

- Multiple applications can run in one process with different data directories.
- Imports do not write files, open the DB or start work.
- `create_app` explicitly prepares an installation; `runtime.start` opens logs
  and scans files without starting translations.
- Shutdown rejects new requests, waits for active operations, stops Socket.IO,
  plugins and owned processes, and closes owned handlers.
- If a worker misses its deadline, close reports a timeout and leaves resources
  in the stopping state instead of falsely reporting completion.
- A production wheel/installer and the job model are not complete at this stage.
  E02 supports editable development installation and the existing source launcher.
