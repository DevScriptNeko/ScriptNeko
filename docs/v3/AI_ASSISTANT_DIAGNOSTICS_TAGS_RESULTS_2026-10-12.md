# Assistant, diagnostics and tags: 12 October results

Historical English summary prepared on 26 October 2026. Original `docs/v3/AI_ASSISTANT_DIAGNOSTICS_TAGS_RESULTS_2026-10-12.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `5fb5e77b9c30547788578b4b4f36917a5870c4861e45fa435805a1c5529d9421`. This records the dated implementation, not new release acceptance.

Schema V53 introduced independent disabled-by-default AI chat, private diagnostics and dialogue tags. At that stage chat read recent dialogue/progress/glossary/tags and required approval for at most two calls plus write proposals. MCP v4 had 25 tools (15 reads/10 writes) with current OAuth/project authority, while live MCP stayed off. Provider snapshots were shared; tag/package history retained remapped authors.

Recorded checks: 37 assistant Python, two tag-protocol, 27 tag/transfer/HTTP/MCP, 23 diagnostic/OpenAPI, 52 existing OAuth/MCP, 55 project-package regressions; 35 Node and 13 distinct GUI cases (5 chat/3 tags/3 diagnostic/2 toggle). These scoped groups are not asserted disjoint. Strict types/Ruff passed; 450 modules had no architecture violations, 224 routes/255 operations no contract errors. The source package included 64 new-module files and no DB/config/logs/keys.

A private verified V50 backup preceded V53. Health was ready; original canonical tables' counts/hashes and FKs remained unchanged. New private tables were empty, no live conversation/report started and unauthenticated APIs returned 401. Exact receipts/failures remain archived. Later permissions/budgets/actions supersede the initial chat scope; see [Assistant](../development/AI_ASSISTANT.md).
