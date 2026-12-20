# Project cards

The administrator dashboard and the member project list use the same Neko
`project-card.html` partial. Administrators clone its template and members
receive server-rendered cards from the same authorized dashboard snapshot.
`workspace-project-card.js` writes literal text, cover URLs and project routes;
requests and mutations remain with the containing workspace. The primary action
opens the dialogue editor. Translation start, pause and resume belong to the
project's Translator, rather than a second queue control on the project card.
Cards expose their primary workspace link without a secondary action menu.

## Canonical counters

`GET /api/v1/dashboard` includes a required `progress` object on each project:

```json
{
  "translation": {"done": 41566, "total": 43718, "percent": 95, "status": "pending"},
  "review": {"done": 320, "total": 1842, "percent": 17},
  "tasks": {"done": 3, "total": 12, "percent": 25}
}
```

The values above illustrate the contract, rather than sample data installed in
the application. Percentages are produced by the service, not guessed by the UI.

* **Translation:** saved non-empty targets different from their sources, out of
  all imported editor dialogues. `NULL`, an empty string, and a source copied
  unchanged do not count as translated. The file catalogue used by Translator
  and the dashboard share this exact SQLite predicate. Both round the ratio to
  the nearest integer, so the same saved content has the same percentage.
  Human edits count without requiring an AI job. Stored dialogues still count
  when their source file is missing; unimported files contribute no dialogues.
  Neither file completion nor job progress changes this content metric, and
  the percentage has no job-based 99% cap. Explicit project pause, active real
  jobs, and paused real jobs take precedence in that order over the content
  status; otherwise all translated dialogues mark a non-empty project completed.
* **Dialogue review:** canonical editor entries whose `entry_status` is `edited`
  or `approved`, out of all imported editor entries. A saved translation alone is
  not evidence of review. Files that have not been imported have no editor-entry
  evidence and therefore do not invent a dialogue count.
* **Tasks:** resolved tasks out of all readable project tasks. Current task
  assignment changes relevance and unread badges; it does not hide tasks from
  other authenticated project members. Guests cannot read the dashboard.

Empty denominators show `0 / 0` and `0%`; an empty project is not marked completed.
All percentages round to the nearest integer. Counts are formatted
with the selected UI locale, and captions follow the central English fallback.

## Boundaries

The dashboard transaction applies verified account/project visibility before
aggregating counts. One scoped SQL statement groups translation, review and task
evidence for all visible projects; translation and review share one entry
aggregate. It returns no dialogue text, task descriptions,
attachments or covers' image bytes, and its query count does not grow with the
number of projects or files. Retired or inaccessible projects cannot contribute
to a member's counters. The member page consumes this projection directly and
excludes drafts.

`workspace-projects.js` is the single owner of search, status filtering,
sorting, layout controls and filter counts. Refreshes keep the selected filters;
the obsolete second search filter and direct card queue commands have been
removed. Desktop list cards use a compact horizontal row with the portrait
cover and project identity on the left, the three progress axes side by side,
and the primary action on the right. Named `project-card` container queries
adapt to the card's available width in both list and grid layouts: at 880 px or
less the identity and action sit above the meters; at 560 px or less the card
uses a smaller cover, three compact meter columns and a full-width action.
This presentation preserves the canonical counters and existing card functions.

Contracts: `schemas/dashboard.openapi.json`, `docs/workspace-project-card.d.ts`
and the theme DOM contract. The presenter performs no mutating API calls and
does not discard or recover workspace commands.

## Verification

`test_project_card_projection.py` verifies local/team profiles, zero counts,
stage-based review, task scope, private/retired/revoked projects, partial saved
translations, source-equal/blank/missing targets, real job status precedence,
catalogue parity and the shared member projection. Related cover SSR and pagination
tests preserve covers and authorized lists with more than 100 projects. Existing
dashboard scale checks retain their fixed connection/query budgets.

`test_v3_project_cards_ui.cjs` uses a disposable installation and real API task
commands to verify review/task counters, literal long names, three meters,
English/Polish switching, preserved filters, sorting, list/grid views, editor
routes and member-only controls. It checks widths 320–1780 px
in light/dark modes. `test_project_cover_ui.cjs` exercises original image upload,
preview, both project pages, member access and removal. Obsolete card queue/status
browser cases were removed; canonical project-status API scenarios remain.

Targeted acceptance on 2026-10-06: 13 backend projection, cover/SSR and member
pagination checks passed; three existing dashboard query-budget/failure checks
also passed. Eight Chromium card, dashboard and home presentation cases and four
updated canonical API/menu cases passed. Real cover and card scenarios passed
in Chromium and WebKit. Strict TypeScript, including both new presenters,
passed. Tests use disposable fixtures rather than live Island data.

Targeted saved-content correction on 2026-10-07: 14 local/team project-card
projection checks and five existing catalogue/query-budget/failure checks passed.
These cover catalogue parity, missing files, NULL/empty/source-equal targets,
real job state independence, visibility and one bulk aggregation as stored
document counts grow. No production database was changed by these checks.

Targeted navigation verification on 2026-10-07: ten card/home scenarios passed
in Chromium and WebKit; three dashboard and 22 affected navigation scenarios
passed in Chromium, with eight representative navigation scenarios also passing
in WebKit. These exercise the primary Editor route, sidebar Settings and Tasks,
Settings section keyboard order and focus, and preserved standalone Translator
file controls. Quoted-folder navigation waits for the published empty catalogue
before leaving the Editor, and retains its no-page-error assertion.
