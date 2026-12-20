# Automatic graphic localization

The optional Graphics module has **Gallery** and **AI Team** views. Enable Graphics
in project settings, then configure and enable its AI workflow. Administrator
access is required for configuration, paid admission and controls. Current project
members can read authorized history. Providers are discovered through registered
plugin `image_input` and `image_edit` capabilities; the host contains no vendor
or model list for these roles.

## Operation

Two modes share the same durable workflow:

- **Detect text** inspects originals for the project source language, saves OCR
  evidence, adds the configured tag and marks eligible assets To do.
- **Localize and verify** also submits an image edit, compares the generated image
  with its original and publishes a new localized version after successful QA.

Select assets in Gallery, use its current filters, or choose the whole project.
Admission freezes at most 100 asset identities, source versions/hashes, project
languages, context, instructions and public plugin plans. Both source and target
languages come exclusively from project settings. Graphics AI has no language
overrides. Its configuration response contains readonly project language metadata;
these fields cannot be submitted inside workflow settings. Saving settings and starting a run require the
current opaque configuration revision and an exact operation ID. A changed
language/context invalidates a stale form. Credentials are resolved privately at
dispatch and never included in snapshots, history or packages.

Each run has a shared limit for calls, token reservations and image-edit jobs.
Reservations include UTF-8 prompt bytes, provider-declared input bounds and
bounded output. This is a conservative admission limit, not a currency estimate.
Image edits also use the existing installation/account spending ledger. A run
cannot reset these limits by moving to another asset. Provider responses cannot
select another paid model or create another job.

Stages are `detect → edit → quality → publish → done`. A positive scan requires
the configured confidence, the project source language and complete usable image
coverage. QA requires preserved meaning, target language, readability, layout
and artwork, no remaining source text, complete comparison coverage and no
uncertainties. A failed or uncertain check leaves the original intact and does
not publish the candidate. Existing human localization and changes to source,
metadata, tags or revision stop automatic replacement.

## Images, cache and recovery

Analysis uses metadata-free tiles from the display-oriented original, with
coordinates mapped back to that original. Input limits are explicit: at most 10
tiles per call, provider byte/edge limits, 8192-pixel edges and 16 MP original.
Large artwork exceeding the tile budget has `truncated=true` and incomplete
coverage; it cannot establish absence of text or pass automatic QA.

The cache key includes original SHA, frozen public provider implementation/model
and settings, instructions, languages, reference context, preprocessing version
and actual tile evidence. Cache hits do not incur another model call, but still
require current permissions and matching source/revisions.

Checkpoints live in `ai_team_graphic_workflow_items`; model attempts remain in
`ai_team_attempts`. Pixel editing reuses `graphic_image_edits`. No second model
queue or artificial user account is introduced. Pause blocks the next dispatch,
including queued image edits. Cancel does not restart an in-flight call. Saved
responses are parsed locally after recovery. A dispatched call without a durable
response becomes uncertain and is never automatically charged again. Explicit
retries remain subject to the same run budget.

Published versions retain one canonical image blob. Successful publication
releases duplicate private job buffers; an applied image preview resolves to its
authorized project version. Presence shows the exact asset and active role
(`graphic_detector`, `graphic_editor`, `graphic_quality`) while its real lease is
active. A paused, disabled or revoked workflow does not claim live activity.

## Public contracts

See [AI Team OpenAPI](../../schemas/ai-team.openapi.json) and
[image edits OpenAPI](../../schemas/graphic-image-edits.openapi.json).

- `GET/PATCH /api/v1/projects/{project_id}/ai-team/graphics/config`
- `POST /api/v1/projects/{project_id}/ai-team/graphics/runs`
- Existing run list with optional `kind=graphics`, details and controls.
- `GET .../runs/{run_id}/graphics/{graphic_id}` for one full OCR/QA observation.
- `GET .../runs/{run_id}/attempts/{attempt_id}` for one exact technical exchange.

Run details contain compact attempt summaries and OCR previews. The browser
loads complete analyses, prompts and responses only when their item is opened.
It shares one history controller with the dialog AI Team and restores it when
leaving Graphics. Updates use project realtime events and the existing bounded
fallback; hidden views do not poll. Pending mutation journals preserve the exact
command when its outcome is unknown.

MCP `list_ai_team_runs` accepts `kind`; `get_ai_team_run` pages summaries and can
read a selected graphic's detection/QA fragments or an attempt's exact exchange.
Read grants do not initiate paid workflows. All reads recheck the current OAuth
grant, account, project and optional module. Image references grant no additional
rights to another user's uploads or private jobs.

## Packages and migration

Schema 59 adds typed attempts, checkpoints and the analysis cache. V58 row values
and history are preserved during the migration. Project ZIP export retains
settings, immutable workflow scope, attempts and full normalized observations
with image references. Imported settings are disabled and runs are inert
`imported` history. Private jobs, leases, spending authority and live cache links
are not imported. An unpublished private candidate is an explicit
`external_missing` reference. Published/source versions are remapped to the
imported project's canonical versions. See [project packages](PROJECT_PACKAGES.md).

Schema 60 removes the former graphics source-language override. Saved workflow
settings use the project language pair exclusively. Historical runs retain the
language actually used by their captured requests in their frozen context. Any
unfinished older workflow becomes inert imported history; unsent image calls
are cancelled without charging and uncertain dispatched outcomes keep their
spending reservation. Version 59 packages are explicitly upgraded at import;
current API commands reject the removed language-setting fields.

Offline acceptance tests cover simulated vision → image edit → QA → publication,
cache, recovery, conflict/budget/permission gates, package round trips, MCP and
desktop/mobile history. These tests do not claim accuracy of a particular model
or visual quality of real generated translations.
