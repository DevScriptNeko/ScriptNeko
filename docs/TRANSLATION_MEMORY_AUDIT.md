# Translation memory diagnosis — 10 September 2026

Historical English summary prepared on 26 October 2026. Original entry `docs/TRANSLATION_MEMORY_AUDIT.md` is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `f5cfa4dd3c347b4e69b1985f2a7427357943ccf68e861f6fdb070e207a1f66f1`. This is a dated record, not new acceptance.

Read-only SQLite inspection, including WAL, examined a report of an unrelated suggestion in ISLAND. The historical project contained 2,567 TM records with nonempty targets. The source had no exact match. Character similarity was 62.745%, above the old 60% threshold; the incorrect-looking suggestion was reproducible directly without a browser request race. There was no evidence that those two records had been swapped during persistence.

## Recorded corrections

Approximate matching moved to 80%, bounded candidates, no forced suggestion and no fuzzy match below five characters. Exact matches still worked for short text. NFC/case/whitespace normalization preserved punctuation, tags and numbers. `autojunk=False` supported long ordinary text. Results identified source/target, usage count, similarity and exact/normalized/fuzzy match type.

The editor displayed the source for review and interpreted usage as saved edits, not suggestion clicks. Selection changes cleared stale suggestions; request generation and record identity guarded response rendering/clicks. Literal text used listeners rather than interpolated onclick code and respected locks. Project-owned locking coordinated DB/cache publication; connection cleanup was explicit.

## Evidence and limits

Tests covered matching/Unicode/length, project isolation, cache/concurrency, HTTP authorization and UI response order, literal HTML, stale clicks, locking and responsive themes. Historical commands and an old backup-local Playwright dependency remain in the archive as evidence, not current setup instructions. No production translation/TM record was changed.

An 80% character threshold is not a semantic guarantee: negation/number changes can remain highly similar. Suggestions were reviewed rather than auto-applied. TM captured edited translations, not a complete import index. The original cache was process-local.

M04u later removed the old routes/facades. Current versioned API, durable generations, language-pair scoping and commands are in [Translation memory](development/TRANSLATION_MEMORY.md). These historical measurements do not revalidate owner data today.
