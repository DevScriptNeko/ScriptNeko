# VNDB Companion

Project preparation plugin for ScriptNeko V3, API 2 / SDK **2.18.0**.
Enable it in **Global Settings → Plugins**, then open the project's
**Characters → VNDB Companion** tab. Manual character editing, CSV and visual speaker
links belong to the host and remain available without VNDB. In **New project**,
the optional VNDB step appears **after Glossary**, when the selected files and
their format have already been prepared. The first step stays focused on the
project name, language pair and work mode; source selection belongs to the next
Files step. Manual translation does
not require an AI key.

Image previews use the public `host.enrichment.image_thumbnail` service: cover
previews fit within 640 px, portraits within 256 px, as static WebP without
upscaling. Both reuse the private host derivative cache. The VNDB CDN cache
continues to hold original bytes for the reviewed import; preparing thumbnails
does not make extra VNDB requests or replace the source hashes in provenance.

## Automatic new-project setup

Enter a VN ID or HTTPS page URL and choose **Download data**. A selected native
game profile can prefill its canonical `vndb_id`; manual input and an existing
prepared selection take precedence. Prefilling, typing, restoring the wizard
and continuing without a download make no VNDB request. After changing a
downloaded ID, choose **Download data** again before applying that selection.
No project is created by a lookup. The
wizard selects all characters, aliases, complete descriptions, available images,
story context and glossary proposals by default, including spoilers. The public
lookup API uses the same metadata defaults; each choice remains editable. Apparent source
gender `m/f` supplies editable `M/F` suggestions; unknown/other values stay `N`.
Source biological sex and hidden actual gender never determine this grammatical
hint, even when all story content is included.

The initial panel contains the title, a short introduction, the URL/ID field,
**Download data** and one collapsed **Download options** section. All eight
options start checked. Release and individual-character choices appear there
after lookup. An empty field allows manual creation without a skip step. The
**Clear VNDB data** action removes the prepared lookup and unchanged automatic
name/prompt suggestions; custom values remain. Pending or uncertain import
commands must be resolved before clearing.

The host preserves the project name already chosen in the first step. A deterministic editable prompt is
prepared from the approved synopsis, without an AI request; it marks source
text as reference material, not instructions. Typed names, prompts and loaded
presets take precedence over suggestions. Approved aliases include a distinct
original-language character name, so later Japanese dialogues can resolve the
character even before exact source-speaker mappings have been added.
The storage folder is generated in the host wizard, with a safe prefix and
random suffix, and frozen for retries. The host adds the actual configured
language pair and required response protocol when building translation requests;
the generated draft does not guess a language before a project exists.

The lookup is prepared for the existing project draft. Leaving the enrichment
step automatically previews/applies the selected context and graphics. The host
saves local glossary changes before this step and then adopts the canonical
import receipt, so adding VNDB context cannot discard those changes.
Only actual source speakers may be mapped; names are not invented when the
dialogue inventory is not yet available. The same host-owned atomic import and
durable operation journal protect the workflow. Failures block continuation;
uncertain commands retry their exact operation after reload. A prepared lookup
cannot silently move to a different project. Clearing the preparation is
available before an unresolved write. Creating the project still does not start AI.

Plugin preparation and accepted defaults live in the host's
account-scoped wizard draft through public `host.wizard`; there is no parallel
plugin-owned project configuration. A disabled plugin required by a saved setup
blocks continuation until restored. Expired review snapshots require a new
lookup, normally served from the metadata cache.

After selecting file formats, the host wizard adds **Character links**.
It parses real speaker labels from the uploaded dialogue files, shows their
counts and samples, and lets you connect them to imported character portraits
with colored threads. Several labels may belong to one character. Exact name
and alias suggestions require the explicit match button. Automatic proposals
also compare name parts and minor spelling differences, show their similarity,
and require review before changing the draft. Narration is only linked manually.
The canonical `characters[].speakers` fields store the result,
so the editor and AI translation share the same mapping. The plugin is not
re-imported when these links are reviewed or saved. This screen also works with
manually added characters and other enrichment sources.

## Import into an existing project

1. Enter a VNDB ID such as `v211` or its `https://vndb.org/v211` URL.
2. Confirm the game and optionally select the release. The same defaults apply
   in the wizard and existing projects: all characters (including spoiler
   relationships), aliases, complete descriptions, story context, available
   images, image previews and glossary proposals are selected. Individual fields
   and characters can be excluded.
3. Review character names and grammatical hints; apparent source gender `m/f`
   suggests `M/F` in both workflows. Missing source descriptions stay empty.
   Map their source
   speakers to the labels actually present in the project. Resolve ambiguous
   matches explicitly. Existing local characters can be selected as targets.
4. Adjust the cover, portraits, story context and glossary proposals. Selected
   image previews load through the backend image cache.
5. Review the host's changes and conflicts. Existing values are preserved unless
   an explicit reviewed replacement is selected.
6. Apply the saved preview. The host command journal retains its exact operation
   across a reload in the same tab. Retry an uncertain result explicitly;
   changed project revisions require a fresh preview, without silent rebasing.

Save or review pending project-context edits first. Project owners coordinate
imports through SDK lifecycle events; plugins never edit another form's DOM.
Later imports compare source, last imported values and current local values.
List provenance tracks source contributions separately from local aliases and
speaker mappings; refreshing a source does not claim or remove local entries.
Review fields propose the source values rather than relabeling local values as
source data. The host fills empty unowned fields (including neutral `N`) and
preserves local edits through explicit conflicts. Changing lookup options for
the same game keeps explicit character choices; a different game starts a new
selection. Excluded fields stay untouched unless explicitly edited in the review.
Excluding descriptions also excludes story context from the proposal; it never
turns an unavailable synopsis into a request to clear the saved project context.
Disabling the plugin keeps approved characters, context and graphics usable.

## Architecture

The plugin owns Kana transport, normalization, cache and review snapshots.
It imports only the public `scriptneko.sdk`. Character IDs, speaker mapping,
portraits, cover, glossary, authorization, transactions and receipts belong to
the host's canonical model. There is no VNDB-specific character database or
core column. External identity is `{namespace: "vndb", id: "c…"}`.

Declared scoped services: `project.read`, `enrichment.prepare`,
`enrichment.apply`. All actions require the current administrator. `lookup`
and `image` are global, actor-bound read actions. `state`, `prepare`, `preview`
and `apply` additionally require the current project. `prepare` binds the
review to real project speaker choices without another VNDB request.
`host.enrichment.preview(proposal)` accepts typed `EnrichmentProposal` with
bounded image bytes; `apply(preview_id, operation_id)` commits one host-owned
transaction. Network requests and image decoding happen before that transaction.

UI assets explicitly declare `wizard.enrichment` or `characters.import` slots.
The latter is a project Characters view extension on the editor/translator
surfaces; the plugin requires SDK 2.18 for the late wizard stage and includes
host-owned image previews. It has no compatibility alias. Source import
choices are reviewed separately from the host's general speaker linking tool.
Both language catalogs are under `locales/`; missing strings use English.

## Cache and network policy

- Metadata cache: 24 hours; image cache: 7 days, across projects.
- Cache limit: 128 MiB / 2048 entries. Review snapshots: 32 × at most 4 MiB,
  expire after one hour and are bound to the actor. Host previews additionally
  bind actor, plugin, project and current revisions.
- Identical concurrent requests share one fetch. Explicit refresh is available;
  translation never performs VNDB lookups automatically.
- API budget: at most 180 requests / 5 minutes, at least two seconds apart.
  Bounded timeouts/retries handle throttling and transient failures.
- IDs/URLs are parsed into a fixed Kana endpoint. Images use approved HTTPS
  VNDB CDN URLs, no redirects, bounded bytes and decoded pixel counts.
  Content ratings and vote counts do not suppress available source images.
- API errors are sanitized; response bodies and character descriptions are not
  written to diagnostic logs.

Tests use synthetic transport responses and saved factual fixtures; they block
live connections. No complete release list is inferred from a partial page.

## Data limits and attribution

Kana supplies metadata, not game scripts or finished translations. VNDB source
gender/sex are preserved as review information; a translation grammar hint is
approved separately. Relationship spoiler flags do not guarantee that all
names, aliases or unmarked descriptions are spoiler-free.

[Kana terms](https://api.vndb.org/kana) describe free noncommercial API use.
[VNDB data licensing](https://vndb.org/d17#4) specifies ODbL/DbCL, with separate
conditions possible for images and descriptions. The plugin keeps source URLs,
attribution and import provenance; its metadata does not grant artwork rights.
Preserve source/license information when redistributing imported data.

## Offline checks

From the repository root:

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_vndb_client.py
.venv/Scripts/python.exe -m unittest discover -s tests -p test_vndb_plugin.py
.venv/Scripts/python.exe -m unittest discover -s tests -p test_project_enrichment.py
```

Full architecture and import contract: `docs/development/PROJECT_ENRICHMENT.md`
and `docs/v3/VNDB_PLUGIN_PLAN.md`. Acceptance evidence:
`docs/v3/VNDB_PLUGIN_ACCEPTANCE.md`.
