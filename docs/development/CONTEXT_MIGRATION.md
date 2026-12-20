# Project context — one-time K05b migration

Since SQLiteV24, prompt, characters and glossaries use only current project metadata.
GET, edits, samples, Live Test/job preparation read no old files/translator_glossary table.

## Model and boundaries

- _configuration: current version 3, version, prompt, characters, story_context;
  characters have durable IDs, aliases, speaker mappings/references. V36 upgrades
  v2 transactionally; oldest-source adoption directly createsv3.
  [Details](PROJECT_ENRICHMENT.md).
- _glossaries: version 2, pairs keyed by canonical source: target, e.g.en: pl; each has
  terms/conflicts.
- Missing pair in a valid aggregate means a new empty glossary, not import.
  Missing/unsupported aggregate version blocks services rather than pretending
  empty configuration.
- New projects receive both immediately. Public configuration/glossary APIs
  retain revisions, authorization/existing fields.

context_adoption marks batch completion. context_import_attempts archives each
attempt: prior aggregates, full historical SQL records including authors/dates/
notes, filenames/read hashes/problems. Evidence is neither active glossary nor
public API. Originals/historical tables stay and belong in data backups.

## Transfer rules

Bootstrap owns installation lock before exposing services. All projects, evidence
and completion marker share one transaction; process/commit failure safely retries
whole batch. Stored _configurationv1 wins for prompt/characters, including
deliberately empty values. Only absence permits prompt.txt/characters.csv import.
Old files UTF-8/UTF-8-BOM; CSV exactly2 columns; historical gender interpretation retained.

For each discovered language pair:

1. Stored _glossariesv1 wins, even empty; IDs, notes, registered conflicts preserved.
2. Otherwise merge historical table with _configuration.glossaries, or CSV if
  that glossary is absent.
3. Single-source terms remain. For shared terms, selected seed supplies translation,
  including empty; SQL supplies note. Different translations both enter editor-visible conflicts.

glossary.csv means en→pl; glossary.<source>.<target>.csv other pairs, including
inactive pairs. Filename/case/canonical-pair collisions never choose arbitrarily.
Symlinks/junctions rejected. Per file4 MiB, inventory256 files/64 MiB. read_sha256
means bytes actually read; oversized: true hashes only bounded prefix. Active
configuration/glossary validators still impose field limits. Empty terms,
duplicates, invalid data/versions block project adoption without losing content.

Invalid projects retain old aggregates/report problems; others may work. Batch
still marks complete; restart does not retry damaged projects without explicit
retry. Changed files detected between read/end abort transaction. Stop external
file writers during upgrade; this is not a transaction with external filesystem.

## Review and retry

Back up/trial a separate copy following [OPERATIONS](../OPERATIONS.md). Tool
requires stopped server/explicit data directory:

```powershell
.venv\Scripts\python.exe tools\context_migration.py --data-dir "D:\NekoData" report
.venv\Scripts\python.exe tools\context_migration.py --data-dir "D:\NekoData" retry --project-id "ID_FROM_REPORT"
```

Bootstrap may run pending schema/adoption migrations on first tool invocation;
no workers/provider. Report includes ID, readiness, translation-conflict count,
attempt ID, field/reason problems, file metadata; no prompt/glossary contents.

Fix indicated source on a controlled copy, retain original, retry. Invalid stored
aggregates outrank files; recover valid backup rather than deleting aggregate
to force fallback. Attempts append evidence, never overwrite it. retry exits0
success,2 still-invalid context,1 denied/operation failure. Ready projects cannot
reimport; current changes use configuration/glossary APIs.

## Explicit import and recovery

Project ZIP import validates/transfers context from staging before catalog
publication. Data, project, receipt commit together; invalid context leaves no
published directory. Approved-upload retry uses receipt without overwriting
later edits. Panel CSV import remains explicit API write, no automatic sync/export
back into old files.

Backup/restore preserves current aggregates, attempts/completion marker. Old files
in restored data never regain precedence. Downgrade needs matching code/data.
Implementation:[migrator](../../src/scriptneko/bootstrap/context_migration.py),
[schema](../../src/scriptneko/adapters/persistence/context_adoption.py),
[tool](../../tools/context_migration.py). Tests:[adoption/failures/restore](../../tests/test_context_migration.py),
[ZIP import](../../tests/test_project_imports.py), configuration, glossary, languages,
preview/job snapshots; synthetic data only.
