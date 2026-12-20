# One remembered game installation for launching and applying translations

## Implementation plan

1. Replace the launch-only HTTP resource with one `game-installation` resource.
   Its private host binding contains the game root and an optional verified EXE,
   scoped to this installation, administrator and project. No arbitrary absolute
   path, command, argument or window handle is accepted over HTTP.
2. Native folder and EXE pickers update this same binding. An EXE under an existing
   game root retains that root, including `bin/x64` layouts. Another folder keeps
   the EXE only when it still belongs to the selected installation. An EXE alone
   initially supplies its parent or a containing trusted original import root;
   the application plan independently verifies the actual archive destinations.
3. Local Windows application uses the shared host binding and the existing
   verified native export pipeline. Export, staging, complete rollback copies,
   integrity checks, atomic per-file replacement and durable recovery happen in
   a bounded background operation with SSE progress. The user explicitly presses
   Apply; remembering or restoring a location never writes to a game or starts it.
4. Prevent launching or rebinding during application or unresolved recovery.
   Stop/restart must not automatically replay game writes. Preserve uncertain
   operation receipts and require explicit recovery. Existing browser recovery
   journals must be recognized and never overwritten or silently discarded.
5. Keep browser-granted application for remote clients, whose game folder belongs
   to a different machine. Store its actual directory handle in account/project
   scoped IndexedDB, restore without prompting or writing, and regrant access only
   following an explicit click. This capability cannot be reconstructed from a
   native absolute path; do not pretend otherwise.
6. Verify native filesystem transactions, host binding, authorization, idempotency,
   recovery and browser persistence on disposable synthetic fixtures. Exercise
   both orders (folder then EXE, EXE then folder), nested executables, changed
   roots, reload and restart. Never apply to or launch installed games in tests.

The host's remembered path is not included in project exports. Importing a project
onto another computer cannot carry local execution or game-write authority.

## Canonical HTTP contract

The only installation resource is
`/api/v1/projects/{project_id}/game-installation`. The launch-only resource was
removed; there are no compatibility aliases. GET returns `{success, available,
directory, executable, revision, application}` with names only. Remote GET is
redacted and does not inspect private installation storage.

- `POST /directory-selections` and `/executable-selections`: `{operation_id}`.
- `POST /launches`: `{operation_id, location_revision}`.
- `DELETE /executable`: `{}`; preserves the selected game folder.
- `GET /operations/{id}` and `/events`: selection/launch receipt and SSE.
- `POST /applications`: `{operation_id, backup, include_images, launch_game, location_revision}`.
- `POST /recoveries`: `{operation_id, location_revision}`.
- `GET /applications/{id}` and `/events`: application/recovery receipt and SSE.
- `POST /applications/{id}/cancel`: `{}`; requests cancellation of that exact
  application. It never cancels recovery or replays an application/launch.

Mutation IDs are 32 lowercase hex characters. The installation revision is 64
lowercase hex characters, stable across restarts and derived from the private
directory/EXE evidence. It is an optimistic concurrency check, not an access
credential. All commands require administrator/project authorization, direct
loopback, exact same origin and CSRF. No command accepts a path or command line.
Replaying an ID with a different intent is rejected. Retries after uncertain
acknowledgement read the existing receipt and never repeat a write or launch.
If no receipt exists, only an explicit retry may resubmit the same ID and exact
persisted intent. Reload and status reads never resubmit a command. The durable
server ledger admits that ID at most once, even when the first POST arrives late.

The Apply menu's **Run game** checkbox defaults to unchecked. The host persists
`launch_game` with the application intent and uses the already selected EXE.
It enters the `launching` phase only after a verified successful filesystem
commit and after releasing the write lease. A deterministic child operation ID
uses the launcher's existing durable process ledger. Selection, reload, SSE,
recovery and failed application never start a game. An interrupted handoff is
reported as uncertain and is never replayed automatically. Launch failure is
reported separately from the successfully applied translation; it does not
roll back a completed translation. Remote clients cannot launch an EXE on the
host, and the checkbox explains this restriction or the need to select an EXE.

**Include translated graphics** defaults to checked. The explicit `include_images`
boolean is frozen in the application and export intents; a changed choice needs
a new operation ID. Disabled means original images, including restoration of
originals if a previous application localized them. The menu displays that
meaning when unchecked. Image localization rows and approved image blobs are
excluded from the disabled snapshot and its revision witness. Only dialogue
changes are merged into mixed archives; all required containers and multipart
volumes remain in the verified export. This option is not an archive-size or
disk-space optimization. The destination plan stays identical between choices,
so repeated application and recovery use the same verified installed-state model.

The browser application also sends this choice to
`POST /api/v1/projects/{project_id}/game-assets/exports` as the required JSON
`{operation_id, include_images}`. Export receipts expose the frozen choice only
at `selection.include_images`; application receipts expose their own
`include_images`. The ordinary Download action explicitly includes graphics.
Browser clients reject a mismatched choice in preparation or progress receipts.

## Cancelling application

The floating progress card contains **Cancel** throughout preparation and file
replacement, including after reloading a native operation. The explicit native
command persists `cancellation_requested` and returns the authoritative receipt.
The same SSE observer stays attached. A lost cancellation acknowledgement does
not mean that work stopped; the UI keeps the operation identity and permits an
idempotent cancellation retry. Closing the menu is never cancellation.

Cancellation is cooperative. Export workers stop through the existing codec
checkpoints; the application waits for their terminal acknowledgement. Filesystem
checkpoints stop checking, staging, copying and replacement. If files were already
replaced, verified rollback restores their prior state before the native operation
becomes `cancelled`. Rollback itself cannot be cancelled. An unsuccessful rollback
remains `recovery_required`, never a falsely successful cancellation. Temporary
recovery copies are retained even with permanent backups disabled.

The final `committing` checkpoint arbitrates with cancellation under the native
operation ledger lock. An accepted earlier cancellation rolls back. Once final
commit starts, cancellation returns the actual operation unchanged; it cannot
interrupt durable completion or terminate a launched game. The UI disables Cancel
while committing, launching or restoring. Recovery is deliberately non-cancellable.
No-op applications pass through the same commit decision before optional launch.

Remote browser application aborts its local streams, completes rollback and
explicitly cancels the associated export through
`POST /api/v1/projects/{project_id}/game-assets/exports/{operation_id}/cancel`
with `{}`. Merely aborting an HTTP request or SSE observer does not cancel a
server worker. An export remains `cancelling` until its worker unwinds; ready or
failed exports are returned unchanged. Browser final verification is cancellable
up to a synchronous `committing` notification immediately before durable commit.
Cancellation uncertainty stays visible and must be reconciled; it is not shown as
`cancelled`.

Cancelling does not delete operation history, frozen snapshot evidence or source
imports. Workspace staging is removed by the codec transaction on failure;
remaining operation-owned evidence stays available for diagnostics.

Application failures retain actionable, allowlisted native export causes:
`disk_space` is presented as `storage_full`. Historical `export_failed` receipts
can expose the same safe diagnosis through the owner/project bound
`GameAssetExports.failure_code` query. This query never calls the export status
method, which can resume preparation, and never rewrites historical receipts.
Unknown or missing child diagnoses keep the generic export failure. Status text
wraps in the floating meter, and a reload restores the last failed result without
submitting a new application or launch command.

## Focused verification

Use `test_native_game_application.py`, `test_native_game_application_service.py`,
`test_native_game_application_integration.py`, `test_local_game_launcher.py`,
`test_game_native_picker.py` and `test_game_launch_http.py` for host checks.
`pnpm test:game:native-application:ui`, `pnpm test:game:directory:ui`,
`pnpm test:game:application:ui` and `pnpm test:game:launch:ui` cover the local
and remote UI, reload, permission restoration and stale tabs. The directory-store
suite uses a disposable persistent Chromium profile to exercise real IndexedDB
structured cloning of directory handles. All filesystem writes target synthetic
temporary fixtures; installed games are never changed or launched.

Verified on 2026-10-19: 89 launcher/picker, 11 HTTP, 19 coordinator, four actual
NTFS integration cases, 28 filesystem-engine cases (one additional Windows
symlink-privilege skip), eight directory-store browser cases, nine native UI,
four remote browser application and six launch UI cases. Strict types, locale
usage, architecture and HTTP surface checks passed. The controlled live rollout
verified served assets, the canonical resource, removal of the old endpoint and
unchanged project/Island data without invoking any native command. Receipts are
under `.artifacts/game-installation/`.
