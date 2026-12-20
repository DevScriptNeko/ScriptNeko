# SQL query review — 11 October 2026

Historical English summary prepared on 26 October 2026. Original entry `docs/security/SQL_QUERY_REVIEW_2026-10-11.md` is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `73b8a421af88c63f002cc129783121a8c87354310647885dabeeeba894f2b416`. This is a dated record, not new acceptance.

The AST inventory covered all current V3 sources, not only a diff. execute/executemany/executescript candidates included non-SQL service methods; counts were not query counts or correctness proof. Manual tracing checked every dynamic fragment's origin. Text/record IDs were SQLite binds; table/column/sort/predicate syntax came from closed code definitions.

| Area | Reviewed boundary |
| --- | --- |
| dialogue_queries/editing/edits/transfers/export/plugin host | Fixed ENTRY_SELECT/joins/order; closed source/target/update fields; escaped LIKE metacharacters; bound text, revisions, identities and pagination. |
| tasks/accounts/projects/covers/enrichment | Validated filters/update fields, fixed projections; IN constructs only add the required number of placeholders. Attribution/descriptions remain data. |
| MCP OAuth | Fixed role predicates plus optional literal-search predicates; bound actor/text/page/time; versioned V47 DDL. |
| chat/notifications/statistics/discussions/attachments/catalog/workflow/dashboard | Closed tables/scopes/joins/identity helpers; current account/project visibility; cursors, posts, files and names never become syntax. |
| jobs/batches/diagnostics/queue | Contract-validated filters/states, fixed optional predicates and JSON paths; bound identity values. |
| project package transfers/engine/people | Closed field maps/SECTIONS/BY_NAME/_SCOPES, validated references before ID allocation and bounded IN placeholders. Imported table labels do not choose arbitrary SQL tables. |
| attachment limits | Two fixed project/dialogue scopes with bound sizes/limits/IDs inside the shared quota transaction. |
| schema/migrations | Versioned local DDL/name lists and quoted SQLite catalog identifiers. Trigger restoration trusts the installation database, never imported project ZIPs. |
| SQLite wrapper/offline tools | Repository-supplied SQL only; no HTTP SQL execution. Transaction mode chooses fixed BEGIN variants. Offline roundtrip/benchmark/seed/restore tools use closed tables and binds. |

Calls in appearance/global-settings/recipes/spelling services, recipe HTTP, translation jobs and some team-load tools were service commands and were not misreported as injection.

## Executed checks and limits

`tests/test_security_sql_injection.py` executed eight local/team HTTP/service scenarios with syntheticA/B projects: literal payload search, LIKE escaping, rejected sort/limit/scope syntax, edit/history persistence, tasks/glossary and second-order values. Tests checked unchanged schema/accounts/other-project data. No payload targeted ISLAND or a real database. Login/object access/queue regressions are listed in the main audit.

No injection was demonstrated in inspected paths; this is not proof for every future query. New repositories must bind values, select identifiers from closed maps and authorize current scope before execution. An arbitrary operator-selected local SQLite database remains trusted by that operator; this review did not sandbox malicious DB files. Exact inventories and original SQL source mapping remain in the archive.
