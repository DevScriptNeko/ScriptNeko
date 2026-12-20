# Application folder cleanup — implementation and test plan

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-10-23. Scope approved by the maintainer: tidy the application and its
distribution without splitting the product or moving user/game data.

## Target and sequence

1. Record the current source allowlist and top-level workspace inventory in
   private `.artifacts/folder-cleanup-20261023/` receipts. Preserve the dirty
   working tree; no reset, destructive clean or database/game migration.
2. Centralize installed application resource paths. Keep resources and Python
   modules together initially; explicit plugin/theme roots and existing data
   directory selection retain their meanings. Avoid changing the frozen native
   patcher's source closure solely for this cleanup.
3. Build the user-facing package with a small outer root: startup/install
   launchers, README, LICENSE, SOURCE.txt and `system/`. Put one complete shared
   application tree in `system/app/`, preserving its internal relative paths.
   Keep platform/runtime and legal/source delivery material under `system/`.
   The current source bootstrap remains honestly online; do not invent an
   offline runtime or rename the game patcher to the application launcher.
4. Verify the outer package and unchanged inner application manifests, one
   product version and exact source/build/notices closure. Fail on unsafe,
   duplicate, case-colliding, missing or modified package entries.
5. Group inactive generated reports, build output and design references under
   `.artifacts/` after checking tracked references and any active consumers.
   Preserve a reversible inventory/receipt. Keep source/development dependencies
   and active environment paths working; do not hide broken paths with symlinks.
6. Update source allowlist, CI, English installation/distribution documentation
   and developer folder map to match actual behavior. Retain historical test
   receipts as historical, not proof of a newly changed artifact.
7. Build and extract the real compact candidate in paths containing spaces and
   Polish characters. Test both Windows and Linux against the same app snapshot.
   Record results, limitations and any source layout work still deferred.

The exact source tree remains the source of truth for one application/version.
Legacy import modules are not moved individually while their import contract
is still used. Full source/build material stays accessible for GPL delivery,
inside the technical tree rather than scattered over the end-user root.

## Acceptance matrix

| Area | Verification |
| --- | --- |
| Source/data boundary | Before/after allowlist ledger; private trees excluded; default and explicit data paths unchanged; no installed games touched |
| Application resources | Installed root independent of current working directory; themes/static/locales/schema/plugin/native paths follow the relocated tree; explicit overrides preserved |
| Package safety | Deterministic archive, all member hashes verified, no unsafe/duplicate/case-colliding names, both manifests agree on app/version/source |
| Launchers | Quote spaced/Unicode paths, forward explicit CLI options and failure codes, do not create user data in the working directory, provide actionable missing-dependency behavior |
| GPL material | Existing release-material guard, browser sources, asset records and frozen patcher source/binary hash validation continue to pass |
| App startup | Isolated synthetic data; CLI data-path resolution, real local/team server/restart, login/assets/health checks from relocated package |
| Workflows | Import/edit/export with offline synthetic provider; existing operations and recovery tests; backup/upgrade/restore preserve settings/plugins/preferences |
| Native and UI boundaries | Native overlay launch path and theme checks; shared architecture check; plugin/theme loaders and selected relevant browser/client regressions |
| Workspace housekeeping | Only explicitly inventoried generated/reference directories move; source/config/data/runtime dependencies retained; moves reversible and paths validated within this workspace |
| Documentation | English manual navigation/local links, complete source coverage and updated CI uses `system/app` |

Do not run another full regression merely because time remains. Expand checks
when a source change, failure or unresolved concern justifies them. Final
receipts are private test data, not publication or universal legal clearance.
