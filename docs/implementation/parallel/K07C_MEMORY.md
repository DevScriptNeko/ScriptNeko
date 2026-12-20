# K07 C MEMORY — Translation memory and project language identity

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/parallel/K07C_MEMORY.md`, original-file SHA-256 `e26639e1c8dc2fffcfb78d0c51b065c39e06791be5deb18056aecfaccce22047`.

Recorded batch: 2–3 October 2026.

## Change

Translation-memory writes, reads and generation counters used project ID. The runtime-owned LRU cache was keyed by identity, language pair and revision. A shared language_pair helper required the exact active project. Existing nonempty-target and usage behavior remained intact.

## Evidence and limits

The report records 60 scoped Python scenarios, one Node scenario and three Chromium scenarios after V28 and related dependencies. Two earlier language-helper checks were repeats within those 60, not additional distinct cases. Full H04 and physical devices remained outside this scope.

The exact commits, commands, test logs and intermediate outcomes remain in the original archive. Synthetic fixtures were used; this summary performs no migration, private-server operation, paid API call or game/device action. Integrated closure is recorded in [Progress](../PROGRESS.md).
