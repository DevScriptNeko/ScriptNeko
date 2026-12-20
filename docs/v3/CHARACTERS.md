# Project characters

Characters is a project navigation view at `#tab=characters`, replacing the former context settings section. It includes Character list, Mappings, Story context and the optional VNDB Companion tab. Navigation availability follows actual project modules/permissions.

Character list separates Dialogue speakers and Character database cards, each with search/count. Speakers include narrator and mapped labels; database includes canonical characters not yet present in files. A mapped speaker opens its database character; an unmapped one offers explicit add-to-draft. Browsing/search creates nothing.

## Sources and model

Manual entry/CSV are core features independent of plugins. VNDB is optional. Other importers use declared characters.import(min SDK 2.3); SDK 2.4 introduced shared thumbnails. They must not create a parallel character/mapping store.

Canonical fields: id,name,gender,desc,aliases,speakers,external_refs. Portrait is a separate resource keyed by character ID. Name is presentation; speakers preserve exact labels, whitespace/case/Japanese text. Empty label is narrator; missing speaker field is not narrator.

External references render source name/ID, for example `VNDB · c123`; manual records are local. All importers share this presentation, with no VNDB-specific host model branch. desc includes description/speaking style. Avatar hover/focus/touch reads canonical cached character context without another HTTP request. Text is literal, viewport-bounded and scrolls long descriptions; it closes on dialogue/view change or Escape. editor-media.js owns avatar/tooltip rendering through renderAvatar shared with the dialogue view.

## Mapping

Administrators can discover speakers using selected formats and assign them. One character may own multiple labels; a label has one owner. Selecting characters/speakers changes only draft. Explicit exact name matching applies only unambiguous names/aliases.

Automatic proposals open a separate review, comparing names, aliases, name components and small spelling differences. Scores indicate textual similarity, not statistical identity probability. Ambiguous results, narrator and assigned labels are skipped. Apply selected changes the shared draft through its existing callback; configuration save is still required. Review pages 100 proposals. Computation yields about every 8 ms and is cancellable. Host-data changes invalidate stale results to protect manual mappings.

character-mapping.js is shared between wizard/project and performs no HTTP/writes. project-character-workspace.js owns presentation/source reads/version review. `POST /api/v1/projects/{id}/speaker-discovery` imports no dialogue/history and calls no VNDB/AI.

Changed sources/formats require reviewing mappings again. Incomplete discovery needs explicit warning acceptance. Recovered/manually entered new mappings without current source review first open fresh Mappings; a later deliberate save commits them. Scanning never clears existing mappings.

## Ownership and permissions

project-configuration.js alone owns configuration/CAS. Settings/Characters share draft, base revision and unresolved immutable intent. Switching views retains the form; Save changes commits the whole shared draft. Lost-response retry sends original payload without rediscovery or substitution by newer fields. Conflicts never silently rebase. Load saved discards only after successful GET.

editor-media.js independently owns portraits. A character must be explicitly created/saved before adding its portrait. Speaker selection/cache use v3:characters-selected,v3:characters-speakers,v3:characters-speakers-request. Readonly members browse/search/scroll mappings/export CSV but cannot discover sources or mutate. Mapper readOnly differs from fully disabled while reads are pending.

## Verification and historical results

`npm run test:characters:ui` uses a local fixture with external transport blocked. It checks real configuration writes, manual characters, literal labels/lines/story context, shared draft, lost responses, conflicts, membership, portraits and desktop/mobile light/dark. `node --test tests/test_project_character_workspace.cjs` covers source freshness, draft refresh, aborts and readonly pagination. Ports: docs/project-character-workspace.d.ts, docs/project-configuration.d.ts.

The 8 October 2026 record reports seven character scenarios,15 configuration/settings regressions, seven portrait regressions, six local-cache VNDB scenarios, eight mapping-component and eight read-controller scenarios passing.25 configuration-owner/CSV tests, strict TypeScript, Neko contract and catalog audit passed too. Plugin-slot/SDK checks separately rejected old settings.context. Seven additional list-separation cases covered independent filters, multiple labels, literal labels/narrator/manual records/permissions/portraits.

Two description/provenance UI cases covered 1440/390 px light/dark, safe literal rendering, no hover HTTP, selection changes/Escape/touch and no tooltip for unmapped labels. Automatic mapping recorded 13 cases before performance changes, then eight related cases including cancellation/invalidation, bounded spelling distance and indexed/full-scan equivalence. A481-character name was not truncated; cross-page selection/ties/aliases/existing mappings were protected.

A local 10,000-label/1,000-character measurement was approximately 103 ms typical/9.3 s adversarial, with 1–2 ms initiation and cancellable work. These are dated measurements, not universal performance promises. Historical screenshots/logs are in .artifacts/characters-acceptance, characters-lists-acceptance, character-profile-acceptance and character-mapping, retained in the original guide's archive. Read-only live checks observed unchanged saved ISLAND context/cache; all mutations used disposable data, no production import.
