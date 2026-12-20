# Editor startup and background synchronization

`startEditor` publishes editor:ready once after foreground reads/catalog/initial selection, including empty catalogs or failed reads. `html[data-editor-ready="true"]` exposes the same state to later scripts. Configuration works without files. Ready does not mean every document has imported.

`imports.startupSync()` runs in parallel; foreground startup never waits for its acknowledgement. Large projects continue POST/document-sync batches while menu/settings/selected dialogue remain usable. Synchronization has its own button state.

Background selection refresh waits for the short foreground barrier, protecting an initial deep link from a fast response. Late responses refresh the currently selected file while preserving dialogue identity and existing draft/save owners. A lifecycle ticket invalidates reads on suspend/disposal. After catalog failure a successful retry restores the initial selection only if the user has not chosen another one.

Startup does not independently open tasks. Tasks/navigation own task parameters, tabs, details/history. Late startup/retry cannot restore an old captured tab. DialogueController retains newer file/entry selections.

Post-sync reads refresh data rather than call selectFile again. Fields/resources/unchanged AI/TM remain visible. File generation, refresh number and lifecycle ticket own the snapshot. Navigation within the file remains usable; publication preserves the selection current at response time. File/queue/newer-refresh/suspend changes invalidate publication. A superseded null catalog result is retried only while its owner remains current.

Editing.refresh uses monotonic revision merging and preserves canonical entry objects. It neither rebinds the view, completes/retries uncertain commands nor replaces local drafts. EntryView updates navigation counters separately. Only an actual source change invalidates AI/TM; unchanged source retains content/tab. Deleted selection or first entries in an empty file require a new selection using the fetched snapshot.

Focused regression: `pnpm test:editor:refresh`; owner merge checks: `node --test tests/test_editor_snapshot_refresh.cjs`.

After consuming a dialogue link, remove only file/entry; overlay=1 is one-shot after startup. Cleanup reads the current URL and preserves hash/history/other parameters, including changes made while loading.

## Historical evidence

On 6 October 2026, `test_v3_startup_ui.cjs` recorded 6/6 Chromium passes on isolated fixture 20238. Cases covered empty project/settings/task deep links/Back; delayed catalog with newer tab/hash/query; failed catalog and successful retry; paused real sync ACK on desktop/mobile without blocking readiness; newer dialogue/drafts while saving; fast sync while foreground entry reads waited. A later targeted mobile test preserved its 1300 ms ACK/pagehide behavior.

The original command and exact evidence remain in the maintainer archive, entry docs/v3/EDITOR_STARTUP.md. Synthetic projects/tasks were cleaned and target restored through CAS after pending saves. No paid AI, native integration, tunnel or private server was used. This scoped Chromium result was not a three-engine gate declaration.
