# Task posts acceptance — 10 October 2026

**Historical acceptance.** Schema 44, package format 2, counts and live-host
observations below describe the 10 October checkpoint. They do not describe
the current schema/package version or certify a later installation. Current
contracts are [Tasks](../development/TASKS.md) and
[project packages](../development/PROJECT_PACKAGES.md).

Delivered in V3: post-owned task attachments, reply attachments, emoji insertion,
local animated GIF preview, eight explicit-state reactions and reactor nicknames.
The standalone attachment box is removed. Root attachments follow labels; linked
dialogue follows progress. Media ownership and reactions are portable in project
package format 2. SQLite schema 44 preserves earlier task attachment data.

## Verification

- 11 new backend/migration tests; 6 existing attachment tests; 48 existing
  task/workspace/poll tests: passed. Windows schema fixtures now explicitly
  decode UTF-8 reaction characters.
- 10 independent security tests across local/team profiles: passed. Two media
  cases were repeated against final code, including historical NULL MIME images,
  generic-file 404 previews and bounded GIF decoding.
- 4 new browser scenarios and 19 existing task scenarios: passed. Retested only
  cases affected by fixes or obsolete fixtures. New coverage includes lost
  acknowledgements, immutable retries, exact downloaded bytes, two accounts,
  emoji caret insertion, linked dialogue, mobile nicknames and Escape.
- Views checked at 1440, 1280, 390 and 320 pixels in both themes; creator checked
  at 320 pixels. Screenshots reviewed for spacing, clipping and overflow.
- 62 package/provenance/snapshot/HTTP/extension cases verified. New round trips
  retain reply ownership, original animated GIF bytes, declared MIME, every
  reaction and distinct historical nicknames under many-to-one account mapping.
  Cross-task references, invalid media/emoji and forged image bytes are rejected.
- TypeScript, scoped Ruff, theme DOM contract, HTTP surface and architecture
  checks passed; localization audit has no missing, invalid or unused keys.

## Running installation

Port 20134 restarted with schema 44 after a SQLite backup in the installation's
backups directory. Authenticated read-only checks confirmed new controls, absence
of the old box and new task/reply DTOs for all three Island tasks. /healthz is
ready (HTTP 200). Foreign key check returned no violations. Counts retained:
6 projects, 87,437 dialogue rows, 87,058 editor-history rows, 3 tasks and 4 replies.
Functional test writes use disposable fixtures only, never the running Island.

## Artifacts and reproduction

Screenshots/logs: `.artifacts/task-posts*`.

```powershell
$env:PYTHONPATH = 'tests'
& ./.venv/Scripts/python.exe -m unittest test_task_posts_v3 test_task_posts_security test_task_attachments_v3
node node_modules/@playwright/test/cli.js test --config tests/playwright.task-posts.config.cjs
node node_modules/typescript/bin/tsc -p tsconfig.boundaries.json
```

GIF support uses user-uploaded files with explicit play, without an external GIF
search provider. Per-task upload quotas: 20 files/32 MiB total, 8 MiB per file.
Automated browser emulation is not a physical-phone or assistive-device audit.
