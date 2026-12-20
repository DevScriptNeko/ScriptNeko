# Madman, first run, deployment and 50 UI languages

Status at the recorded checkpoint: implemented, 26 October 2026. One application
and one shared source tree. The counts and tests below remain that dated evidence,
not a claim that the current revision reran those checks. Current UI/source and
package acceptance require their own matching receipts.
Acceptance is scoped to recorded source and package fingerprints, not every game or platform.

## Work streams

1. Implement the bounded, durable Madman workflow from MADMAN_MODE_PLAN.md: reuse import, AI team, graphics, export and patch services; enforce finite work and expose recovery controls.
2. Add the AI-assisted subchoice, compact plan and persistent run dashboard. Old drafts migrate to Assisted; selecting a card never dispatches a model request.
3. Move first administrator creation into a browser wizard protected by a local one-time capability. Open the system browser after readiness for desktop launches. Preserve remote/server boundaries and existing accounts.
4. Add an explicit local administrator-password recovery command with account/session revocation; no remote password-reset backdoor.
5. Share six validated light/dark color presets between first-run and normal appearance settings.
6. Verify Linux team deployment and database exposure. Document reverse proxy, permissions, backups and the limits of host-level protection.
7. Build offline packaging around the same application code and platform-specific bundled runtimes. First launch must not synchronize or download dependencies. Keep an online source-development path separately labeled.
8. Add twenty complete UI locales, retaining all existing thirty and translating new feature keys in the complete fifty-locale set.

## Acceptance

Use synthetic fixtures and stub providers for paid workflows. Exercise duplicate starts, bounded costs/turns, pause/stop/resume, restart, uncertain calls, ACL changes, failed export and patch creation. Never turn skipped/unsupported stages into a complete translation.

Exercise first-run races, existing-account denial, capability/CSRF/origin checks, weak passwords, reset session invalidation and browser readiness. Use disposable data only.

Check source/package integrity, clean offline start, no database/static exposure and Linux deployment. Test all locale keys/parameters and representative scripts/RTL layouts. Preserve provenance/notices and document any binary-distribution gate that remains open.

## Implementation checkpoint — 26 October 2026

- Browser first-run and explicit local administrator recovery: implemented;
  Windows/Linux unit and actual Chromium browser acceptance recorded.
- Shared six-palette registry and normal settings selector: implemented.
- Data-directory public-resource guard, owner-only POSIX creation and configurable
  trusted Host values: implemented; Windows5PASS/1POSIXskip and Linux6PASS.
- Madman backend: 23 fault/flow cases and 2 native import-to-patch cases passed on
  each OS. Linux also ran the 6 data-boundary cases. Synthetic providers were used.
- Madman UI: 3 actual Chromium scenarios passed, including pause/reload/resume and
  completion. Wizard/client/appearance Node checks: 61PASS. Schema11 migrates prior
  AI drafts to Assisted without acquiring autonomous consent.
- Offline runtime export, manifest and launchers: implemented. The same reviewed
  checkpoint ZIP passed actual Windows and Linux acceptance. Later source requires
  a new ZIP and matching receipts; a checkpoint is never relabeled final.
- Fifty UI languages: 3989 host and 139 first-party-plugin entries per language,
 450 catalogs and 206400 entries. Independent structural checks bind source pins,
  exact keysets, metadata, parameters, markup and RTL controls. Final usage checks
  passed with zero missing references, confirmed unused keys or fallback entries.
  All fifty languages passed desktop/mobile and light/dark first-run checks:
  200 layout combinations, including RTL. Native-speaker review is separate.
- Bundled PowerShell startup preserves a saved server port unless -Port is explicit.
  Runtime package tests: Windows12PASS/1privilege skip; Linux12PASS/1PowerShell skip.

## Validation boundaries

No paid provider pilot or real-gameplay certification is implied. Strict billing
mode blocks unverified provider bounds; estimated admission is not an invoice
cap. Unknown paid requests retain reservations. Native rebuild support remains
plugin-dependent. Contact-sheet image batching is not implemented. Native-speaker
review remains outstanding even when catalog structure and coverage pass.

First-run browser acceptance includes language direction, light/dark palettes,
mobile and desktop bounds, fragment-token handling and single-owner creation.
Long-script layout failures are retained with their repair/replay evidence.
Offline acceptance uses a fresh Unicode extraction path, bundled interpreters,
all selected product extras, exact catalog verification and synthetic
edit/export/backup/upgrade/restore. User databases and installed games are not
test inputs. Original checkpoint receipts and final artifact receipts stay distinct.
