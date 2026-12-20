# V3 project settings

`templates/runtime/project-configuration.html` and `static/project-configuration.js` own translation configuration in project Settings. editor-project-settings.js still owns description, guest access, download policies, chat/uploads, public statistics and tunnel. Groups/avatars retain their modules. `static/project-cover.js` independently owns the [cover resource](PROJECT_COVERS.md), not the translation payload. Tools hosts synchronization/comparison/import with existing ACLs/confirmations.

## Host integration

Neko groups administrative settings under one navigation bar; mobile uses project-settings-section-select. Presentation does not merge independent owners/APIs for configuration, cover, access, roles and information. The separate Characters view shows canonical characters and real dialogue speakers. Browsing does not add records; explicit add-to-draft does. Search/list remain available without write permission. Public selection/cached-speaker events are in docs/editor-media.d.ts; modules never inspect another owner's private state.

Include `@host/runtime/project-configuration.html` within Settings and the [Characters](CHARACTERS.md) view. Load translation-preview-client.js, character-mapping.js, project-character-workspace.js, then project-configuration.js after shared HTTP/scoped-store/editor-lifetime dependencies. Host libraries do not belong in themes.

Initialize once after editor:ready from scriptneko-editor-bootstrap. Workspace emits document v3:tab-changed with tab/scope=project and stores dataset.v3Tab, so an early deep link survives readiness. Settings/Characters share one configuration/draft owner; other tabs suspend reads. project-character-workspace.js owns mapping presentation; editor-media.js owns portraits. pagehide suspends, pageshow restores the active panel.

Confirmed changes emit v3:project-configuration-saved(projectId,revision) and v3:project-members-changed(projectId,userId). Public ports/factories are in docs/project-configuration.d.ts.

## Data and writes

Both views use one ProjectConfiguration API. PATCH includes read revision, templates,engine,languages,preset/instructions,characters. Glossary is excluded and independently owned. Parser order matters. A missing saved provider is not silently replaced; providers come from the plugin host.

Global instructions are read through GlobalSettings API. Applying a preset explicitly copies text into the draft, without a second global-settings writer. Character CSV is UTF-8 name,gender,description with comma/semicolon, quoting and M/F/N; import appends draft rows, while saving remains separate.

The owner persists original CAS/immutable intent before PATCH in installation/account/project-scoped sessionStorage. Storage failure blocks transport. Uncertain results expose retry of the same command; newer text stays a separate draft.409 does not silently rebase. Load saved replaces local draft only after successful read.

This is desired-state/CAS, not EditService receipts. Do not invent operation_id, glossary writes or competing endpoints. Acknowledgements validate project/revision/saved fields including language normalization. Compare JSON structurally; parser/character array order matters, object-key order does not.

## Preview and team

Fetching a sample is GET, not AI. Translation is one explicit POST through TranslationPreview, with no dialogue write/automatic retry. Request ID correlates, not billing deduplication. Form/tab changes suppress late presentation but do not erase incurred cost; uncertain outcomes disclose possible token use.

Administrative team assignment uses existing Projects members/role GET/PUT. Translator/editor/proofreader roles retain backend policy. Empty roles revoke project access; this form cannot revoke a global administrator's authority. Do not invent CAS/receipts absent from membership API. An uncertain PUT retains exact roles for explicit retry. Accounts are created globally; project settings assign them.

Account discovery uses explicit 100-record More accounts pages. Team display pages 20 people; role reads cover visible people only with at most four concurrent requests. There is no duplicate user/role store. GETs use panel-lifecycle AbortController; PATCH/PUT/AI calls are not retried/undone on tab changes. Late old-opening responses do not render. Delegated listeners and disposal clean subscriptions/object URLs.

## Verification

`node --test tests/test_project_configuration_client.cjs` covers real command ownership, CAS, glossary omission, lost ACK/reload/retry, newer drafts, concurrency, immutable payloads, malformed acknowledgements, storage failure, explicit reload, invalid forms and normalized languages, without paid providers. It includes backend JSON field-order behavior during character saves.

`tests/types/project-configuration.ts` verifies consumers. `tests/test_v3_configuration_ui.cjs` covers actual PATCH/revisions, literal character descriptions, languages/parsers, cross-tab drafts, exact replay after reload, conflicts/discard, roles/member limits. Samples use actual GET; translation POST is intercepted locally before application/provider dispatch. Strict/checkJs/noEmit checks the real JavaScript implementation and public ports, including negative nested-snapshot mutation cases, not merely declarations/wrappers.
