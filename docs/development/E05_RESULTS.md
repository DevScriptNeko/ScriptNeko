# E05 — formats, languages and controlled import/export

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Date: 2026-09-12. Historical status: **done; E05 gate met**. References: [FORMATS](FORMATS.md), [ADR 0006](../adr/0006-formats-and-locales.md). Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

Format API 1 and injected registry unify JSON/XML/CSV/SC/Unity/MSG; old modules are compatibility adapters without duplicate TemplateManager/msg_parser parsers. V1 recipes have schema, validation and diagnostics; ambiguous matches require a persisted choice; catalog reload is atomic. Languages/presets belong to projects; new projects are neutral while migration preserves existing EN→PL/global/custom rules. TM/glossary/provider requests distinguish pairs; Live Test does not overwrite settings/prompt.txt. Import previews show file/DB source+target, keep/import choices and pagination. Apply checks actor, files, recipe, revisions then EditService. Sync does not repeat rejected changes or restore stale output. Export artifacts bind exact revisions, preserve empty text/new keys and retry CSV with historical textual IDs; failure preserves good output and cannot silently omit ZIP files. SQLite V4 adds locale-aware TM/glossary, preserved V3 tables, source history, plans/baselines and artifact provenance; interrupted migration rolled back.

| Check | Result |
|---|---|
| Python before final recipe-catalog correction | 221 tests: 220 PASS, 1 Windows symlink skip; 110.746 s |
| Node SDK/drafts | 11 PASS |
| Full Chromium | 7 PASS 36.2 s; TM/conflicts, mobile import, languages |
| Recipe-catalog correction | 15 transfer tests PASS 21.689 s; deterministic reload race |
| New popup reacceptance | 2 UI PASS 13.9 s; 390 px screenshots reviewed |
| Plugins/themes | 6 manifests/setup/cleanup accepted, no network/tunnel; Neko/Neko Light 23 tokens each |
| Architecture/Ruff | 72 modules, 0 violations; configured Ruff/full F on new modules/tests PASS |
| Inventory | 79 Python files, 170 route/event decorators, 110 write candidates |
| Fresh final-code restoration | 241 verified files; uv sync --locked 47 packages; 223 tests: 222 PASS, 1 skip; 117.637 s |

Format tests covered parse/render roundtrips, IDs, foreign fields, namespaces/tags, quoting, BOM/CRLF, encoding, empty targets, malformed input and replace failures. A synthetic adapter registered without changing the central dispatcher. EN→DE/JA→PL provider-path tests mocked generate and checked system prompts, DTOs, TM/glossary isolation and unchanged Live Test settings. Transfer tests covered stale plans, revisions, changed same-key source, veto/rollback, keep, actor/route binding, retry and artifact metadata.

Private logs: e05-python-final.log, e05-node-final.log, e05-ui-final.log, e05-transfers-final.log, e05-ui-review.log, e05-restore-install.log, e05-restored-tests.log. e05-source.zip restored into a new Unicode/spaces path; full Python regression passed after fresh installation. Documentation status followed the trial; code matched the copy. Injected plugin/TM errors were expected. The sole full-suite skip required Windows symlink privilege; real junction testing passed.

## Limits and handoff

No restart/migration of active 20133. All data and 20135/20136 Playwright servers were synthetic; no paid calls, Linux/remote CI or interactive native-in-game test. Native acceptance covered HTTP/logic/theme validation, not complete GUI/dictionary coverage across systems. Changed JSON/XML/CSV may normalize lexical form. Interleaved-tag MSG/unsupported structures require separate adapters. One process owns a data directory; no transaction with external editors or whole-ZIP instant-snapshot promise. Artifact/plan persistence exists, but automatic retention, durable jobs and individual outbox receivers remained E06/E10; plugin format registration remained E07. Back up/test V4 migration before deployment; never run older code on V4. Next: E06.1 durable Job/Batch/Attempt states.
