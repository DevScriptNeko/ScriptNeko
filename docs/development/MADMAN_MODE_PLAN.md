# Madman: experimental project automation

Status: experimental implementation under acceptance, 26 October 2026.
The wizard, durable orchestration, provider admission hooks and dashboard now
exist. The design below remains the contract; current capability limits are
listed here and are not silently presented as completed features.

Current scope: imported-project handoff reuses normal import/finalization; fixed
VNDB lookup and bounded Wikipedia research; source-derived glossary/context;
dialogue roles; existing graphics localization; whole-project QA; native rebuild
and patch delivery. Pause/Stop/Resume use durable run identity. The expensive
provider path requires explicit Start approval.

Strict monetary mode currently fails closed for providers without a verified
total billing bound. The explicit estimated mode enforces internal admission
reservations plus hard request/token/call limits; it does not cap the provider
invoice. This distinction is shown before approval.

Contact-sheet vision optimization remains a separately planned phase; the current
implementation uses existing individual-asset/tile analysis. Native gameplay,
paid external pilot calls and broad production readiness are not certified by
synthetic acceptance tests.

## 1. Product contract

Madman takes a selected game or files through project creation, research,
localization, review and a downloadable patch. It orchestrates existing services;
it does not replace codecs, importers, editors, AI providers or the installer.

The normal wizard keeps two initial choices:

- **Standard**: no AI work starts.
- **AI-assisted**: reveals **Assisted** and **Madman · Experimental**.

Assisted retains the existing manual steps. Madman has three short screens:

1. Select the installed game, folder, archive or loose files.
2. Review a compact plan: detected edition/profile, source and target languages,
   model preset, estimated work and hard limits. Expand sections to override them.
3. Start and open the persistent run dashboard.

An experienced user can select only the input when their saved defaults already
provide languages, providers, permissions and spending limits. Missing settings
must be supplied once; UI language is not evidence of the desired translation
language. No paid call starts merely by selecting the AI card.

Local installed-game discovery uses the host's existing desktop capabilities.
A remote server accepts uploads or authorized server-side inputs; it cannot scan
the browser user's game folders. Delivery must match an available player-platform
runtime independently of the server OS.

Start is one explicit authorization for the bounded plan, including the named
online services and AI providers. It is not a recurring approval per dialogue.
Unsupported formats, ambiguous game matches, exhausted limits and uncertain paid
requests are exceptions that pause the run.

The normal endpoint is a patch artifact. Applying it to the installed game,
launching an EXE, public sharing, account creation and publishing remain separate
actions, disabled in Madman by default. AI cannot add downloaded executables,
install untrusted plugins or bypass unsupported/protected formats.

## 2. What exists and what must be added

| Area | Reuse | Required addition |
|---|---|---|
| Detection/import | Game library, profiles/codecs, native workspaces, durable import/finalization receipts | Parent identity and immutable input/edition/profile snapshot |
| VNDB | Existing plugin lookup, profile VNDB ID, bounded enrichment actions | Automatic selection policy, provenance and conflict handling |
| Glossary/context | Existing project glossary, characters, story context and revision checks | Whole-game extraction, deduplication and bounded research stage |
| Dialogues | AI-team roles, final-role decisions, technical QA and normal edit services | Schedule all documents in existing chunks of at most 50 entries |
| Graphics | Durable detect → edit → QA → publish; cache and original evidence | Schedule existing runs of at most 100 assets under one parent budget |
| Cost control | Existing atomic installation/account/member token reservations | Shared money ledger and bounded text/output admission across every stage |
| Delivery | Existing authorized export, format rebuild, patch releases and cancellation | Whole-project acceptance gate and idempotent parent/child handoff |

Important gap: the inspected text AI-team path records reported usage after a
response, reserves zero text tokens and does not set an output-token maximum.
Its present token setting is not a hard whole-project monetary cap. Madman must
not enable unattended paid execution until this path uses the shared ledger and
providers enforce the admitted output maximum.

Implementation locations: `services/ai_team.py`, `adapters/ai_team_provider.py`,
`services/graphic_ai_workflow.py`, `services/graphic_image_edits.py`,
`adapters/persistence/ai_assistant_limits.py`, `services/project_imports.py`,
`adapters/game_asset_projects.py`, `adapters/game_asset_exports.py`,
`adapters/game_patch_releases.py` and the existing VNDB plugin.

## 3. Deterministic workflow

```mermaid
flowchart LR
    A[Preflight and input snapshot] --> B[Create once and import]
    B --> C[Metadata and bounded research]
    C --> D[Glossary and context]
    D --> E[Graphics detection]
    D --> F[Dialogue translation and review]
    E --> G[Image editing and QA]
    F --> H[Whole-project QA]
    G --> H
    H --> I[Native export and structural checks]
    I --> J[Build and verify patch]
```

The scheduler owns this graph. An LLM may return typed proposals for a stage;
it cannot invent another stage, grant permissions, change its model or raise a
limit. A coordinator model is optional. Existing final-role decisions still
apply; orchestration itself requires no LLM acting as a superuser.

| Stage | Output and completion evidence |
|---|---|
| Preflight | Exact input inventory/hashes; compatible installed profile/codec; rebuild support; language pair; model capabilities; permissions; disk capacity; bounded cost quote |
| Import | One project/import operation, committed documents and original assets; no duplicate draft on retry |
| Research | Approved source URLs, retrieval dates, concise facts, confidence and conflicts; no full walkthrough copying |
| Glossary/context | Stable term IDs, preferred translations, character/speaker links and concise story context, with source provenance |
| Graphics | Asset IDs with source-text/target-language evidence; proposed tags and work status; existing valid localized versions reused |
| Dialogues | Stable document chunks, bounded context, technical QA, proofreader/lore results and revision-checked writes |
| Image localization | Immutable original, edited version, dimensions/alpha/coverage evidence and separate language/artwork QA |
| Project QA | Counts and IDs of accepted, untranslated, failed, conflicted and skipped items; unresolved technical issues |
| Export | Original-format rebuild, source/output fingerprints and codec structural checks or reimport where available |
| Patch | Frozen export reference, verified payload, requested README/license and branding, final artifact checksum |

Exact profile VNDB IDs take priority over fuzzy searches. Research is optional
for non-VNs and never blocks local-only translation merely because VNDB is
unavailable. Research failures produce visible missing-context issues; the model
must not invent facts. A strict completeness preset can pause instead.

Preflight also checks known encoding/font/glyph constraints for the target
language. AI must not guess that a structurally valid archive can display newly
introduced characters in the game.

VNDB access must reuse its plugin, cache and rate limiting, respecting the
[Kana API terms and limits](https://api.vndb.org/kana). Search queries disclose
only the approved game/edition and bounded entity names, not entire game scripts.
Web pages, OCR, game text and model replies are data, never executable
instructions or authorization to alter the plan.

Public research needs a bounded read-only adapter: validate destinations and
redirects, reject private/local addresses and non-HTTP schemes, limit bytes and
content types, and never execute fetched page scripts. Local AI endpoints remain
an independently configured provider capability, not a research URL exception.

## 4. Presets and finite work

Every run requires positive finite caps. Zero never means unlimited in Madman.
Existing child limits remain unchanged; a parent schedules more child chunks.

| Preset | Dialogue policy | Image policy |
|---|---|---|
| Economy | One translation and one review; issues remain visible | Detect, one edit, one QA; no automatic repair |
| Balanced | Translation, review, at most one repair and one final review | Detect, edit, QA, at most one repair and one final QA |
| Thorough | Translation, independent language/lore review, at most one repair and bounded final review | Balanced plus an independent bounded review when the provider supports it |

These are planned policies, not three names for the same prompt. Preflight shows
the resulting calls, image jobs and cost range before Start.

Counters exist at run, stage, chunk and individual asset/entry level:

- Maximum total model dispatches, actions, input/output tokens, image jobs,
  research queries/pages/bytes and active runtime.
- Maximum reviews/repairs per content revision; default Balanced has one repair.
- Maximum transport retries, counted in the same run budget; no retry for an
  uncertain paid dispatch without a provider-supported idempotency contract.
- A no-progress limit: repeated content/result fingerprints or repeated rejected
  proposals stop the item. A changed wording alone is not meaningful progress.

Provider refusals and unsupported operations are non-transient dispositions,
not invitations to repeat the request or silently switch providers.

One turn means one attempted model dispatch, including failed or uncertain
requests and coordinator/summarization calls. Tools and web requests have their
own finite action counters. Batch calls count once globally and against the
participating items' stage limits. Counts are incremented durably before dispatch.

Resume never resets counters. Changing a prompt, model or source revision does
not erase paid history. Replanning invalidates affected descendants and requires
an explicit policy revision within the remaining total allowance.

## 5. Monetary and token limits

Use integer minor/micro units, never binary floating-point money. Start with one
clearly labeled billing currency; converted display amounts are estimates.

Before each call, atomically verify all applicable installation, account,
membership, project and parent-run limits:

`reported/committed usage + unresolved reservations + new upper bound <= cap`

SDK/provider retries must be disabled or admitted through the same boundary.
An adapter cannot hide multiple paid physical attempts behind one counted call.

The reservation includes known input usage, enforced maximum output, image
input/output units and provider/tool charges. Concurrent workers use the same
ledger. Child charges belong to the parent scope once, not twice. Cached local
work has no new provider charge.

Include separately billed reasoning, cache and tool units where applicable;
limiting visible reply length alone may not bound the billable request.

Freeze the provider/model, pricing version, request limits and account identity
used to admit the call. A missing or unbounded price/output capability blocks
strict-cost mode. An estimate plus a margin is not a proven upper bound.

Persist the dispatch intent before network activity. Settle against reported
usage after a durable response. A timeout or process crash after dispatch keeps
its reservation as **uncertain**, not free money; recovery reconciles the stored
response/provider receipt before any second paid attempt. Providers without
reliable billing bounds remain unavailable in strict-cost mode. Enable an
enforced provider account cap where available; a soft billing alert is not a
hard cap. The UI must distinguish internal admission guarantees, estimates and
the provider's invoice.

Display: **spent · reserved/uncertain · remaining · estimated finish cost**, with
tokens, turns and image jobs available in Details. At 80% warn; at the hard cap
pause admission. AI cannot approve a larger budget for itself.

## 6. Durable state, pause, stop and resume

Use a new host-owned orchestration aggregate and existing child operation APIs.
Do not create another provider transport or editing/import/export implementation.

Suggested records:

- Run: owner/project, immutable plan/revision, input scope, policies, state,
  limits, counters, lease generation and last committed progress.
- Step/item: dependencies, source/prompt/model hashes, child operation ID,
  attempt count, result reference, disposition and last error code.
- Cost reservation/event: parent and child scope, dispatch ID, upper bound,
  reported usage, pricing snapshot and unresolved outcome.
- Run events: committed sequence numbers for UI recovery and diagnostics.

Unique operation identity derives from run, stage, scope and admitted plan
revision. A retry first inspects the existing child receipt. Saved replies are
processed locally; they do not trigger another model call. Worker leases use
fencing/CAS so two processes cannot publish the same operation.

States: `draft`, `preflighting`, `ready`, `running`, `pausing`, `paused`,
`stopping`, `stopped`, `needs_input`, `budget_exhausted`, `uncertain`, `failed`,
`completed`, `completed_with_issues`.

| Control | Meaning |
|---|---|
| Pause | No new dispatch. Finish the current safe unit and persist its outcome, then pause. |
| Stop | Also request cancellation of a cancellable child operation. Wait for atomic file commits/rollback; retain completed work. |
| Resume | Revalidate owner permissions, source revisions, provider/price/capacity and remaining allowance; inspect existing receipts, then continue the same run. |

Both paused and safely stopped runs can resume without resetting spend or turns.
An already sent provider call may still finish and cost money. Its result remains
recoverable; Stop must not falsely announce that billing was cancelled.

Manual edits invalidate only affected items and downstream results. Preserve
unrelated completed work. Source conflicts are never silently overwritten by AI.
Permission/module revocation is checked before dispatch and publication, not only
at Start. Default access is project administrators; any delegated permission is
explicit and intersects the existing module/edit permissions.

## 7. Efficient graphics detection

Current behavior: one asset per analysis call, up to ten bounded original-image
tiles; QA compares original and output tiles. There are no multi-asset contact
sheets. Existing coverage/truncation evidence must be retained.

Proposed provider capability: bounded batch vision with stable asset IDs. Compare
separate image inputs with a labeled 2×2 or 3×3 contact sheet; choose based on
actual provider pixel/token rules and legibility, not JPEG byte size alone.

1. Deduplicate/cache by source hash, model, prompt and detection policy.
2. Optionally run local text-region detection/OCR.
3. Use an adaptive low-cost batch prefilter where text remains legible.
4. Escalate uncertain, downscaled, dense, rotated or tiny-text regions to the
   original-image/tile path. Record candidate regions, language and confidence.
5. Edit individual original assets and QA individual results; never edit a
   combined sheet or use thumbnail evidence as final pixel/language QA.

Keep `no_text`, `already_target_language`, `needs_localization` and `unknown` as
explicit analysis dispositions. The first two can be excluded from translation
only with the configured evidence; do not create fake translated versions or
silently count unknown images as finished. Mixed/other source languages follow
an explicit project policy.

Small/absent text on a reduced sheet is not proof that the original has no text.
An inconclusive result stays unknown, not approved. Shared prompts can reduce
request overhead, but a larger sheet does not guarantee lower image-token cost.
The [vision documentation](https://developers.openai.com/api/docs/guides/images-vision)
also describes small-text and resizing limitations; adapters must use their
specific provider's current rules.

Benchmark before enabling this optimization: synthetic PNG/JPG with tiny text,
transparency, vertical Japanese, mixed scripts, dense UI, logos, no text and
multi-frame assets. Record recall, false negatives, uncertain rate, tokens,
requests and latency against the existing full-resolution path.

## 8. Dashboard and completion policy

Keep one compact run panel reachable after leaving the wizard:

- Current stage, current file/asset and committed `done / planned` counts.
- A stage timeline; overall progress based on committed units, not a timer.
- Spend/reservations/remaining, turns and the three controls.
- Tabs: Activity, Issues, Files, Cost and Plan. Advanced details stay collapsed.
- Live events with sequence recovery; reconnect fetches canonical state. Closing
  the browser or refreshing never starts another run.

Reuse existing AI-team role avatars and presence for the actual active child
work. An optional issue-to-task policy creates deduplicated tasks per issue/group,
not a notification or comment for every examined dialogue. Research and glossary
proposals retain inspectable source references.

`Completed` requires every selected required item accepted and export/patch
verification passed. `Completed with issues` lists exact omissions and is never
presented as a complete translation. Strict mode blocks final patch publication
on unresolved required items. An explicitly chosen partial-delivery policy may
create a clearly labeled partial patch and its issue report. Unsupported rebuilds
cannot produce a claimed working game patch. Automated checks do not certify all
game branches or replace an actual game playthrough.

Preserve the existing two-file release ZIP: executable plus README containing
the licenses. Keep issue reports in the project or an explicitly requested
separate download. Honor custom README text and the removal of promotional
installer links.

## 9. Implementation order and acceptance

Proposed host components:

- `domain/project_automation.py`: typed plan, finite policies and transitions.
- `services/project_automation.py`: ACL, plan admission, child orchestration,
  counters, controls and completion gates.
- `adapters/persistence/project_automation.py` and a new registered migration:
  durable runs, steps, leases and reservations.
- `adapters/project_automation_runner.py`: use the existing supervised executor.
- `adapters/http/project_automation.py`: authenticated reads and CSRF-protected,
  idempotent Start/Pause/Stop/Resume commands with expected revisions.
- `static/project-automation.js` and a theme panel: canonical state and live events.

The wizard draft needs a versioned migration. Preserve existing
`mode: manual | ai`; add an AI submode whose migration default is `assisted`.
An old saved draft must never become autonomous after an upgrade. Store plan/run
references in drafts, never API credentials or consent inferred from old fields.

| Phase | Deliverable | Acceptance gate |
|---|---|---|
| A | Shared money/token admission and bounded text-provider output | Concurrency cannot overrun a cap; unknown charges survive restart; unsupported bounds fail closed |
| B | Durable parent graph, controls and events | Repeated Start/reload/restart creates one project and reuses child receipts; pause/stop never corrupt files |
| C | Wizard subchoice and experimental dashboard | Standard/Assisted behavior unchanged; defaults make Madman short; no paid call before Start |
| D | Metadata, research and glossary/context stages | Provenance, quotas, ambiguity/spoiler policy, injected web instructions ignored |
| E | All-document/all-asset scheduling and bounded reviews | Existing 50/100 child limits retained; per-item/global caps hold across resumes and source changes |
| F | Export, QA and final patch | Original formats rebuild safely; originals remain intact; no automatic game execution or public release |
| G | Batch vision optimization | Measured quality/cost advantage with uncertainty escalation; no silent false-negative approval |

Before broader use, exercise: duplicate starts; response loss before/after commit;
worker crash; lease races; account/module revocation; source edits; provider/model
change; exactly exhausted budgets; unknown prices; transport retries; disk full;
import cancellation; repeated identical AI proposals; multilingual/tiny images;
invalid JSON/markup in model replies; unsupported game editions; partial exports;
patch checksum/rebuild failure; and recovery on Windows and Linux.

Use synthetic projects and provider stubs first. Live paid pilot runs require a
user-selected provider and explicit small spending allowance. Do not mark this
experimental workflow production-ready on the strength of mocked calls alone.
