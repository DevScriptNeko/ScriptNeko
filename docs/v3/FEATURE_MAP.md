# V3 feature map

Navigation is compact; existing engines and public actions remain. This is a location map, not hardware/provider/plugin-combination certification. See [Acceptance](ACCEPTANCE.md) for dated results/limits.

| Feature | Location | Owner/contract |
| --- | --- | --- |
| Projects/search/filters/sort/list/cards/create/export/delete | Projects | Current dashboard projection/presenter. |
| Project setup/sources/recipes/context/AI/access | New project | Shared wizard, durable draft, canonical project roles. |
| AI files/start/pause/resume/queue | Project Translator; global actions in standalone Translator | Jobs/queue API by project ID, exact original-target retry. |
| Translation/review/task progress | Project cards | Three real dashboard aggregates. |
| Provider keys/models/default | Global Settings→Translation→AI providers | Capability-based plugin manager, revision-controlled saves. |
| Integrations/Cloudflare | Plugins | Same manager, nontranslation capabilities. |
| Prompts/parameters | Translation settings | Independent Settings API forms. |
| Accounts/installation roles/module access | Users | Accounts/access APIs. |
| Appearance/light-dark/palettes | Settings/header switch | Appearance API/Neko. |
| UI languages/community catalogs | General | locales discovery, English fallback, browser/mobile/native/plugin contract. |
| Password/sign-out | Header avatar | SelfAccount/Session. |
| Dialogue/source/target/tags/limits | Editor | One edit engine with compact layout. |
| Autosave/drafts/CAS/retry | Editor | Existing write clients/journals. |
| Files/groups/filters/navigation | File panel/editor tools | Files/Search/Workflow. |
| Comments/history/attachments/gallery/annotation | Dialogue resources | Activity/Comments/Media. |
| TM/AI suggestions | Dialogue resources | TranslationMemory/provider. |
| Focus/sidebar/notes | Editor/navigation/right edge | Existing preferences, account-scoped state; dialogue navigation/TM retained. |
| Locks/pipeline/bulk replace/source copy | Editor/project tools | Edit/Batch/Workflow services. |
| Chat/presence/notifications/notes | Project tools | Existing collaboration/realtime. |
| Native/browser overlay/hook/pairing | Editor tools | Device API/local client. |
| Synchronization/comparison/import | Project Settings→Tools | Existing controlled Import/Review and confirmations. |
| Current translation/ZIP download | Editor action area | Export/Download API. |
| Task list/board/filter/pagination | Tasks | Tasks API. |
| Priority/due/labels/progress/checklist/assignee | Task form/details | Task model/migrations/CAS. |
| Task discussion/history/files | Details | Replies/Activity/Attachments ACLs. |
| Task-entry links/deep links | Dialogue/Tasks | Canonical entry identity/detail routing. |
| Glossary/search/CSV/JSON/bulk delete | Glossary | Revision API and explicit exact retry. |
| Stages/activity 7/30 days/people/files/characters | Statistics | Shared two-read controller; public statistics page retains backend policy. |
| Provider/parsers/languages/prompt/preview | Project Settings | ProjectConfiguration. |
| Manual/imported characters/context/portraits/mappings | Characters | Canonical configuration/shared mapper/SpeakerDiscovery. |
| Project cover | Main settings/cards | Separate validated versioned resource. |
| PNG/JPEG localization | Enabled Graphics module below Statistics | Originals/versions/text/compare/zoom/comments/tags/tasks/review/ZIP. |
| Graphics detection/localization | Graphics AI team | Frozen scope/cache/provider roles/shared budget/image queue/QA/version publication; [workflow](../development/GRAPHICS_AI_WORKFLOW.md). |
| Graphics analysis/proposals | Asset AI actions/MCP | Explicit images, capability/budget/permissions. |
| Team/roles | Project Settings | ProjectMembers API. |
| Guests/links/export/upload/chat/statistics | Project access/features | Existing policy/services and optional tunnel. |
| Groups/project information | Project administration | Existing project modules. |
| Community extensions | SDK slots/manager | One public SDK, no separate V3 SDK. |

Current later features such as patch generation, first-run setup and experimental Madman are indexed in the [English manual](../en/README.md); this map is not a claim that historical V3 tests covered later additions.
