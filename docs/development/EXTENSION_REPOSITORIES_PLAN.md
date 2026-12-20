# Extension and game-profile repositories — plan

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 21 October 2026. This is the extended-repository plan, not a claim that its dependency resolver or publisher-trust model is implemented. Basic HTTPS catalogs and individual plugin ZIP installation already exist; [Plugin distribution](PLUGIN_DISTRIBUTION.md) defines their current contract. Standalone JSON profile loading was subsequently implemented in SDK 2.20.0; [New plugin standard](NEW_GAME_PLUGIN_STANDARD.md) records that status. Remaining repository/resolver/trust proposals below are future work and do not alter existing installations.

The user accepted separate engine/codec and game-profile packages on 21 October 2026 and intends to rewrite plugins. This plan does not rebuild existing plugins or automatically transfer them into repositories. New-package/download contracts are designed independently of future implementations. Rewrite scope covers new projects only, without old-project migration; see [New plugin standard](NEW_GAME_PLUGIN_STANDARD.md).

## 1. Product decision

The target distribution contains application core and standard document support. VN-engine/codec plugins and game profiles are installed separately. Existing SDK remains; one engine plugin may support many formats/games. Formats such as HG3 need not become separate plugins.

Add a repository manager under Global settings → Plugins. Repositories are versioned HTTPS package catalogs, hostable on GitHub Pages, author servers, or other static hosting. No central-store account or platform-specific API is required.

Pasting/checking a URL neither installs nor executes code. Users select packages and see all resolved dependencies before download. The application need not disclose project names, dialogue contents, installation paths, game files, or API keys to repositories.

## 2. Compact interface

One row above existing search and below category tabs:

```text
Repository  [ Paste HTTPS address…                         ] [Check] [Sources]
```

After checking, show repository/publisher names, trust status, and available packages. Do not add another search field. Existing Utilities / Engines and codecs / Game profiles categories remain; Installed / Available / Updates selects list scope. Search/state are independent of the URL field. Sources opens a small dialog for saved repositories, statuses, and removal. Removing a source does not uninstall packages.

Rows contain checkbox, name, publisher, kind, version, size, compatibility, state, and expandable details. Details show license, capabilities, dependencies, release history, provenance. Never render remote HTML/JS.

Selection shows Download selected with count/total size. Downloads expose progress, cancellation, and per-package outcomes. Incompatible entries cannot be selected and show specific reasons.

Example: selecting ISLAND resolves missing CatSystem2. The plan shows a profile plus its INT/CST/HG3 engine. When three codecs share one plugin, the whole plugin downloads; the interface must not imply independent download of an internal feature.

## 3. Distribution units

| Package kind | Content | Rule |
|---|---|---|
| Engine/utility plugin | Existing SDK manifest, Python, optional UI resources | Trusted code; separate activation |
| Game profiles | One/more JSON profiles, description, license | Data only; no entry point/scripts |

Profiles identify the required engine and exact codec/format versions. Game-specific CST/HG3 variants remain declared configuration/patches supported by codecs. Data profiles cannot add parser-patch implementations; those require engine-plugin updates.

Package identifiers/publishers are separate from existing plugin, codec, and profile IDs, such as catsystem2:island-pc. Similar repository names cannot take over installed plugins or another publisher's updates. Provenance is bound to pinned keys, not declared repository names. Existing-ID conflicts block publication.

Dependencies identify approved source/publisher, package ID, exact version/hash, or a specific signed release target. The resolver never adds repositories from dependency URLs. Missing previously approved sources stop planning and identify the gap to administrators. Similar IDs across sources are not resolved by list order. Cycles, incompatible versions, and different hashes for the same release fail planning before transfers.

## 4. Changes to existing architecture

This section records proposed integration boundaries; standalone profile-data loading has since been implemented, while the extended package store/resolver remains planned.

- plugin_manager.py: discovery originally covered local plugins/<id>/plugin.json only. Execution/dependencies remain in existing SDK; registries need additional approved user-package paths. Two sources of one ID conflict instead of overwriting by order.
- plugins/*/plugin.py: engines also register profiles and PluginManager.load() enforces manifest agreement. Never append downloaded JSON into their folders. The host's data-profile loader uses the existing schema/profile_from_dict without setup().
- src/scriptneko/adapters/plugin_administration.py: the original owner inference from ID prefixes needs explicit package-provider/required-engine provenance, while retaining existing IDs.
- src/scriptneko/game_assets/catalog.py: retain bounded descriptive reads without executing plugins. Download catalogs describe available packages and do not replace canonical import/export recipes.
- GameAssetRegistry/format registry: currently one active version per ID. The first repository release does not promise concurrent versions of one codec. Versions may remain on disk; switching is controlled after project checks/operation completion.
- appearance/neko/plugins.html and static/plugin-settings.js: extend the existing catalog. Downloads own separate operation state; plugin-settings commands must not replace code files.

New boundaries: repository/installation-planning service, HTTPS transport adapter, signature verifier, package store, HTTP adapter. Services import neither Flask nor downloaded code. Dependency resolution uses verified metadata. Do not create another translator or alternate SDK.

## 5. Open repository format and trust

The proposed foundation is an existing The Update Framework (TUF) client rather than custom cryptography. Versioned ScriptNeko catalogs are signed TUF targets; package archives are separate targets. Verified metadata supplies hashes, sizes, freshness, and keys. See [TUF specification](https://theupdateframework.github.io/specification/latest/). TUF protects update delivery, not author-code safety, and does not replace plugin isolation.

An official initial public key may ship with core without engines. Community repositories require administrator confirmation of initial publisher keys/fingerprints. Downloading a key from the same URL alone does not establish author identity; the interface must distinguish this. Subsequent rotation follows TUF. Signature failures, expiry, or rollback block new installations; installed packages continue offline.

URLs should identify ScriptNeko repository catalogs. Future normalization may map known GitHub/GitLab addresses to explicitly published catalogs; never clone arbitrary repositories, guess entry points, or execute build scripts. Ordinary project URLs without catalogs return clear author guidance.

Catalog metadata includes:

- schema version, repository/publisher identity;
- package ID, kind, immutable version, labels/descriptions, license;
- application/SDK/OS/architecture/Python compatibility;
- artifact target, size, SHA-256 bound to signed metadata;
- package dependencies, library requirements, registered IDs/capabilities;
- for profiles: game, engine, edition, import/export scope.

Plugin versions, package versions, and individual codec versions are different identities; validators check agreement instead of equating numbers. Reusing an ID/version with different bytes is rejected. Index data is checked against downloaded manifests before publication.

## 6. Download and installation

Operation states: checking → plan ready → downloading → verifying → preparing → ready to activate → active. Separate outcomes: cancelled, failed, restart required, incompatible. APIs return operation IDs; connection loss does not automatically restart installation under a new ID.

1. Administrators check URLs; only bounded metadata downloads.
2. Resolver computes selected packages/dependencies, compatibility, disk space.
3. Users see the complete plan, publishers, and code-executing extensions.
4. Stream downloads into staging, checking length/SHA-256.
5. Safely validate archives/manifests without importing Python/JS.
6. Publish immutable packages and separately transact the activation plan. Interrupted transfers cannot resemble valid installations.
7. The host may expose data profiles after plan approval. New/changed code activates through controlled restart after active jobs drain. Downloaded code is disabled by default.

Pre-publication cancellation removes only that operation's staging. After publication, do not report fictional cancellation: show downloaded packages and allow declining activation. Completed shared dependencies remain if another installation uses them.

Example store outside application code:

```text
<data>/extensions/
  registry.sqlite3                 # sources, provenance, plans, activation, receipts
  repositories/<local-id>/metadata/ # trusted TUF metadata
  packages/<local-key>/<version>/<sha256>/
  staging/<operation-id>/
```

The host determines directory names; URL/manifest values never become arbitrary write paths. Files/database require an explicit crash-recovery protocol: atomic directory publication does not transact SQLite. Startup reconciles receipts and revalidates incomplete packages. Orphans are never automatically enabled.

## 7. Security boundaries

- Current administrators only: session, CSRF, same origin, revisions/idempotency; reauthorize before publication/activation.
- HTTPS with certificate validation. Block localhost, private/link-local/multicast/metadata-service addresses and alternate IP representations. Check IPv4/IPv6, DNS, every redirect, and actual connected addresses; string-only URL checks before ordinary requests are insufficient.
- Bound time, redirects, metadata/package bytes, file counts, extracted bytes, and compression ratio. Actual reads consume budgets; ZIP headers alone are not trusted.
- Reject absolute paths, .., UNC, ADS, Windows device names, links/reparse points, special files, and case/normalized-name collisions. Staging cannot escape its operation directory.
- No install/post-install scripts, git clone, URL-derived shell commands, or automatic pip install from repository manifests.
- Initially packages must use supported host-runtime libraries. Incompatible requirements block activation and are visible before download. Isolated community-code workers/environments are a separate later stage.
- Current Python plugins execute trusted code inside the server; JavaScript executes in its page. SDK service declarations are not a sandbox. Signatures prove provenance, not absence of malicious behavior. Do not advertise isolated execution.
- No passwords/tokens in URLs. Future private repositories need separate secret fields and credential-forwarding restrictions.
- Journals record actor, source, publisher fingerprint, versions, hashes, operation, safe error code; never secrets/game content.

The first-release decision is to include approved current game-assets runtime libraries from the release lock, without engine plugins/profiles. These are host libraries, not arbitrary community-repository dependencies. The source-install extra remains optional: ISLAND profiles/CatSystem2 alone are insufficient without NumPy/cryptography. A minimal runtime must display official-runtime requirements and block activation instead of pretending two downloaded packages solve them. A future on-demand host runtime installer could use separately signed artifacts/locks, never commands/dependencies selected by foreign repositories.

## 8. Existing projects, updates, and removal

Projects already store profile snapshots/pinned codec versions in src/scriptneko/game_assets/workspace.py. Retain them and add provenance/code-package hashes. Repository profile updates do not overwrite project snapshots. Project export/import transfers dependency locks without automatically running embedded foreign code.

Before update, inspect dependent projects and active import/export/apply/plugin operations. New-project profiles may require other versions, but updates must not break existing exports. One-active-version conflicts block switching and list affected projects. Do not replace pinned codecs with newer ones or change recipes without explicit migration.

Retain older packages for rollback. Code rollback alone does not undo plugin-setting/data migrations: activation needs data backup and tested restoration, or automatic rollback must be blocked. Long-term per-project registries/isolated workers can support multiple versions without this collision.

Uninstall displays dependencies and blocks removal of required engines. Disabling repositories does not disable engines. Installed packages remain usable offline. Code is never silently updated.

## 9. Community tools

Proposed SDK workflow: validate package → build deterministic archive → generate catalog → publish signed release. Authors receive engine/separate-data-profile examples, compatibility specifications, and ready CI workflows. Manifest/index validation executes no plugins; behavior tests run separately in prepared environments.

Packages include required licenses/component provenance. They include no game archives, third-party EXEs, or material the publisher cannot redistribute. Profiles may include edition fingerprints.

## 10. Implementation order and acceptance

1. **Foundation:** package/catalog schemas, signed-repository client, validator, store, resolver, host data profiles, existing-ID provenance.
2. **Downloads/panel:** URL bar, sources, available list, checkboxes, dependency plan, progress/cancellation, staging/recovery.
3. **Lifecycle:** controlled-restart activation, project compatibility, updates/removal, migration backups/restoration tests.
4. **Distribution:** separate rewritten-engine/profile releases, SDK publishing tools, completely clean-install testing.

The original 21 October plan postponed removing installed engines until download/export acceptance. The later 22 October rewrite decision archived legacy engine packages; [New plugin standard](NEW_GAME_PLUGIN_STANDARD.md) governs that actual change. This repository plan itself performs no removal or migration.

Optional future migration of plugins/<id> folders is not a first-release requirement and does not rewrite implementations. If needed, start with manifest/hash inventory and local provenance. Never automatically assign publishers with matching IDs. Repository-package replacement needs explicit comparison of files, provenance, settings, and projects. On restart, discovery chooses approved packages instead of old folders; retain old code for restoration. Do not overwrite/delete user modifications. Old/new sources must not simultaneously register identical codecs/profiles.

Minimum release tests:

- clean core with official game-assets runtime but no engines/profiles → repository URL → select ISLAND → resolve CatSystem2 → import → original-format export; only chosen profiles/dependencies download;
- minimal runtime correctly reports missing libraries and installs nothing automatically from foreign manifests;
- catalog/profile browsing imports no downloaded Python/JS;
- incompatible SDK/Python/OS, dependency cycles, ID/publisher collisions, and library requirements reject without partial activation;
- modified bytes, missing/invalid signatures, forged keys, stale/expired catalogs, key rotation, same version/different hash;
- DNS/redirect/IPv6 SSRF, oversized indexes, ZIP traversal/bombs, symlinks/reparse points, ADS, Windows name collisions;
- cancellation, disk exhaustion, disconnect, double clicks, identical-command retry, permission loss mid-transfer;
- process termination at every publication phase, restart/reconciliation without activating incomplete/unapproved packages;
- updates with open projects/working codecs, dependency-uninstall blocking, old code/data recovery after migration;
- offline operation/source removal preserves projects;
- local plugins/projects remain intact; any future migration separately tests profile/ID/settings/snapshot preservation.

Implementation tests use owned servers/temporary directories; malicious packages remain inert fixtures. They execute no foreign code and apply no output to original game installations.
