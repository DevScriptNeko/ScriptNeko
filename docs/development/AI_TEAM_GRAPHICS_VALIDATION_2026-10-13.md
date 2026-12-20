# AI team graphics — validation 2026-10-13

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Implemented scope

Graphics/dialogues share existing runs with explicit kind; no substitute dialogue document or separate AI worker. Translator, proofreader and terminology/context roles have separately editable dialogue/graphics instructions; host response contract stays strict. Selection supports≤5 graphics and optional private prepared PNG/JPG. Models come from plugin registry; pixel analysis requires declared vision. Actual original/target images are bounded, private and included in pre-call reservation. Proposal approval uses canonical graphic actions plus decision in one transaction. Pixel editing requires additional cost consent and queues the existing durable job. Prepared uploads have run-bound pins, space limits and rechecks of owner/project/state/hash/permissions. A second editor receives only a typed proposal-specific grant. Tasks reference existing image versions without copying bytes. ZIP preserves history/typed relations, not private staging bytes or execution-resume authority.

## Results and discovered defects

Synthetic DBs/images only, no paid/external APIs or Island modifications. Graphics domain/provider/migration/transfer: **22/22 PASS** (role ordering, strict JSON, CAS, transactions/replay, ACL, token reservations, received-result recovery, staging/pins, second-editor grants, HTTP preview, FK migration/exact exchange, ZIP remap without private files). Actual Flask→OAuth→installed MCP SDK: **6/6 PASS, no skips**, dialogue/graphics scopes, revocation, exact retry, review waiting rather than automatic publication, literal-exchange batching. Browser suite: **13/13 PASS**, desktop/mobile, staging/instructions/cost, existing dialogues, presence, ACL, uncertainty, updates/recovery. Two overlapping graphics-workflow reruns after thumbnail correction: **2/2 PASS**, naturalWidth>0, canonical thumbnail route, graphics-specific scope, light/dark/no overflow. Node commands/presence 17/17; boundary TypeScript and focused Ruff PASS.

MCP expansion exceeded old 32-tool catalog limit and caused 503 mcp_unavailable. Transport now explicitly allows 128 while schemas, name uniqueness and scopes remain checked; all 6 transport tests passed afterward. Screenshot review found a nonexistent thumbnail URL; UI now uses public /versions/{version_id}/thumbnail and asserts loaded pixels. TTL tests found pinned expired upload cancellation; canonical staging now atomically removes grant/file.

## Limits

Changed AI-team scope only, not whole-application acceptance. Model responses/pixel edits are synthetic; provider contracts, persistence, budgets, queue and approvals tested without paid calls. Image-editing module/main graphics screen have separate integration coverage. A generated image is not automatically an approved version. Screenshots:.artifacts/ai-team-ui/; isolated fixture 20386 leaves live 20134 unchanged.
