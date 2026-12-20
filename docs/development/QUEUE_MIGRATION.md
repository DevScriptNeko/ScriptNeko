# K05a — Historical progress migration

Since SQLite V23, the database is the sole progress source. `.done` and `.progress`
are not read during dashboard scans, global start,
job preparation or dialogue sampling. There is no second writer.

## Model and execution

`translation_baselines` stores initial state by `project_id/file_key`:
source/recipe hashes, unit count, confirmed IDs with source-text hashes,
requested historical IDs, input evidence and conflict codes.
It impersonates neither a job nor a provider call. Later jobs take precedence;
the baseline is used only before the first job is created.

`queue_adoption` records completion of importer version 1. Schema V23 adds
tables but does not open game files. After composing parsers/services,
bootstrap performs one transaction under the exclusive installation-directory lock:

1. Inventories markers from active projects, including subdirectories.
2. Checks paths, content, sources and existing translations.
3. Writes baselines with evidence or conflicts.
4. Commits everything with the completion marker.

Infrastructure failure or process interruption rolls back the whole batch. The next
start begins it again. After success, restart does not scan markers,
even if changed or removed. Having no markers also completes migration:
copying them into the installation later does not change queue state.
The importer neither translates, deletes nor overwrites anything. Requested IDs are
retained even if a source/parser is unavailable, so later repair
does not lose evidence of completed work.

Marker reads are limited to 4 MiB plus one byte for overflow detection.
`read_sha256` hashes the bytes read; `oversized` means
it does not cover the entire oversized file, which remains original evidence.
Progress is a full JSON list of strings/integers; boolean, float,
object, damaged UTF-8/JSON or limit overflow means a conflict.
Numbers normalize to text IDs; `001` stays `001`. `.done`
requests confirmation of every source unit. A marker alone is not evidence.

Confirmation requires a database unit with the same ID/source and a target
other than NULL. An empty string is a saved translation and remains completed.
Unknown IDs, missing saved targets, missing source/recipe and case collisions
enter the report. Symlinks/junctions and ambiguous marker names
abort migration; we do not follow them. Marker changes during import
also cause rollback. The operator must stop external writers.

## Normal operation

A fully verified baseline appears completed and is skipped by
global start. A partial baseline creates completed batches and batches
to translate. Only the latter reach the provider. Publication rechecks
source, recipe, baseline and targets in the same transaction as the job.
An edited target remains completed if still saved and the source still
matches; a change during job preparation aborts publication.

The dashboard receives baselines and confirmed sources in bulk from the same
authorized transaction as projects/jobs. It opens no extra read
per file. The target job takes precedence by canonical document ID;
released evidence is skipped. Validation remains shared with job publication.
Source hashing uses chunked reads with the unchanged 64 MiB limit.
[Measurement and consistency under concurrent edits](R02_BASELINE_RESULTS.md).

A baseline conflict shows a file error and blocks a new request. The global
queue reports a rejected item. Editor and translation import remain
available. No existing job is replaced or automatically resumed
based on historical evidence. Uncertain state and renewed-cost confirmations
retain their previous contract. Explicit job reset does not inherit a baseline.

## Operator procedure

Before updating, back up code/data. Run upgrade on a copy
following [OPERATIONS](../OPERATIONS.md). Do not delete old markers or
edit the migration ledger. After migration, with the server stopped:

```powershell
.venv\Scripts\python.exe tools\queue_migration.py --data-dir 'D:\ScriptNeko data' report
```

The report contains project ID, file key, counters, conflict codes, hashes
and relative evidence paths; it contains neither translation text nor secrets.
It does not start the queue. The tool uses the application factory and may complete
a migration not yet performed. The lock rejects use with an active server.

If translations exist only in old output, open the editor, inspect preview
and import the correct file through DocumentTransfers. Stop the server, then:

```powershell
.venv\Scripts\python.exe tools\queue_migration.py --data-dir 'D:\ScriptNeko data' reconcile --project-id '<ID z raportu>' --file-key 'dialogue.json'
```

Reconcile compares the current database/source with stored IDs. It does not reread
markers. Original evidence is preserved. It neither removes a damaged-marker conflict
nor resolves name collisions. Results may still contain conflicts; inspect
the report before starting the queue.

If deliberately discarding all initial progress for a file:

```powershell
.venv\Scripts\python.exe tools\queue_migration.py --data-dir 'D:\ScriptNeko data' release --project-id '<ID z raportu>' --file-key 'dialogue.json' --confirm-retranslation
```

This lets the next new job request **the entire file again**, including
previously confirmed units; it may incur new costs. The command itself
neither creates a job nor calls a provider. It records the decision and retains
evidence. It does not replace reset or confirmations of an existing job.

## Restoration and evidence

Baseline/completion marker live in the same SQLite as translations/jobs.
Backup/restore transfers them together without a new data tree. After restoring
a newer database, modified marker copies do not trigger adoption again.
Rollback requires pre-V23 code/data from the same backup.

[Migration tests](../../tests/test_queue_migration.py) cover empty targets,
no repeat provider call, conflicts, explicit decisions, publication CAS,
restart, V22→V23, backup/restore and actual process termination before commit.
Queue/dashboard tests check local/team; Linux also checks case collisions.
Results and acceptance scope: [PROGRESS](../implementation/PROGRESS.md).
