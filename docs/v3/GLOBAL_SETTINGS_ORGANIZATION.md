# V3 settings and module organization

The 8 October 2026 audit reviewed Neko pages/partials, settings, editor/queue/collaboration/parsers/plugins/overlays. Each domain should have one configuration owner while contextual tools remain at their use location. This guide retains the organization and marks older layout observations as historical.

## Global organization

| Category | Contents |
| --- | --- |
| General | Interface language; administrators also server port/restart/effective state. |
| Translation: parameters/instructions | Concurrency, batch size, retries, timeout, delay, default instructions. |
| Translation: AI providers | Default for new projects; activation, models, keys/options/actions of translation-capable plugins. |
| Translation: prompt presets | Catalog/create/edit/delete saved instructions. |
| Spellcheck | Personal editor/native activation and project/selected language, Windows dictionaries, local download/refresh. |
| Plugins | Nontranslation integrations such as Cloudflare/Discord/quality; utility/engine/profile catalogs and package installation. |
| Appearance | Web package, display mode, palette/decorations. |
| Users | Accounts/installation role/active state/password reset/project access/module permissions. |
| File formats | Parser catalog, authoring and project assignment. |

Presets/format editor are not separate top-level categories; the latter opens from its catalog. Desktop/mobile derive from one category definition. Administrative sections remain administrator-only. Members do not request administrative APIs on opening General; their General/Spellcheck use the same owner, with independent personal spelling contract. [Proofreading](../development/PROOFREADING.md).

plugin-settings.js categorizes by capability, never provider-name lists. One catalog/command/form per plugin; shared dialog sits outside hidden panels. Tab changes neither copy secrets nor destroy drafts. Explicit refresh confirms draft discard. Enabled/Disabled writes only activation while retaining settings drafts; ACK updates button/checkbox/provider list. Failures remain visible with closed forms. Wizard shortcuts open AI providers.

UI grouping creates no batch secret save/new API. Port/parameters/presets/default provider/plugins retain commands/revisions, immutable retry and one-time draft recovery. [GlobalSettings](../development/GLOBAL_SETTINGS.md).

## Contextual module map

| Location | Responsibility |
| --- | --- |
| Projects | List/cards/search/sort/open/create/export/delete and actual project counters; current useful filters rather than manual status maintenance. |
| Global/project Translator | Global queue start/pause in standalone Translator; project AI files/jobs/attempts/logs/diagnostics in project view. Default parameters remain global. |
| Wizard | Sources, recipes/context, manual/AI choice, glossary/characters, review/access; configures a new project, not a parallel global configuration. |
| Editor | Files/groups/filters/dialogue/tags/limits/navigation/autosave/drafts/conflicts/locks/assignment. |
| Dialogue resources | TM/glossary matches/row AI/comments/history/attachments, bound to current entry. |
| Tasks | List/board/filter/status/category/priority/due/assignee/checklist/discussion/history/files; contextual entry creation is a shortcut to the same owner. |
| Glossary | Terms/notes/search/sort/import/export/bulk delete; editor matches/wizard initial glossary have valid contextual views. |
| Statistics | Stages/progress/activity/people/files/characters/date ranges; standalone renderer shares authorization. |
| Project settings | Independent configuration/cover, languages/parsers/provider/instructions, team, access/features, tools and information owners. |
| Characters | Canonical characters/narrator/descriptions/CSV/portraits/mappings/story context, separate from later project-settings layout. |
| Collaboration | Chat/groups/presence/waves/notifications/personal notes, not AI configuration. |
| Editor options | Tag highlighting/spelling/text/focus/shortcuts as editor/browser preferences. |
| Hook/overlay | Matching/connection/game state/browser-native windows/launcher/local credentials; native appearance has its own CSS contract. |
| Account | Password/language/sign-out. Project activity belongs to editor tools and retains its permissions. |
| Recovery | Conflict/draft/retry/ack/login/unavailable-project state belongs to the operation owner. |
| Extension panels | Contextual manifest UI/actions; plugin configuration stays global. |

A repeated read-only preview or contextual shortcut is not a duplicate writer. Historical General/Context section positions in the original audit preceded later restructuring; use actual current navigation/contracts.

## Deliberate retained boundaries

Project forms keep distinct persistence owners. The administrative standalone Translator shares settings/format/wizard partials rather than copies; unifying/removing its routing/deep links needs separate functional acceptance.

Historical checks exercised isolated section saves, dirty CAS, lost ACK/exact retry, old drafts, permissions, provider/extension config and desktop/390/320 px themes. Evidence remains under .artifacts/settings-organization-20261008 and settings-regroup, plus the original archive. No user projects were test fixtures.
