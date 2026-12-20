# Third native-engine wave — historical seven-edition record

Approved 18 October 2026. Former plugins were later archived/replaced; this table records historical evidence rather than current distributed support. Current authority: [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md), [rewrite status](../development/game-plugin-rewrite/STATUS.md). Complete original journal remains in the maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Scope and recorded results

Parallel family work retained per-plugin tests/owners while common SDK, locks, manifests, distribution, and integration were coordinated centrally. Game inputs stayed read-only; ISLAND/If My Heart Had Wings were protected. Plugins received no host paths and executed no game scripts.

| Edition / family | Historical file/native evidence | Host evidence |
|---|---|---|
| Iwakura Aria Demo / MAGES |17 MPK2, MES1, PNG/WebP |Import, edit, ZIP, atomic refusal |
| Dies irae / Malie |Four DAT, active scenarios, choices/UI, full DZI |Import/edit/ZIP/atomic refusal; final choices/UI delta separately recorded |
| Evenicle 2 Clinical Trial / AliceSoft |AFA3, AIN14, EX, QNT/DCF, FLAT/AJP |Functional import/edit/ZIP/refusal; separate test-DB cleanup failure/finalizer repair |
| Sakura no Uta Demo / Artemis |Full PFS6/PFS8, AST2, PNG/JPEG |Full HTTP import 24827 rows, edits/ZIP/refusal; 9858 physical entries independently checked |
| Please Be Happy Demo / Naninovel |334 files, 3850 fields, 2470 graphics, Addressables |Complete import/edit/ZIP/refusal on final code |
| TOUCHSTARVED Demo / Naninovel |Five files, 3621 fields, 1492 graphics/1526 views, COW resources |Complete import/edit/ZIP/refusal |
| WAGAMAMA HIGHSPEC Demo / KiriKiri Z |Seven XP3,6907 entries, 4357 fields, 4046 graphic assets/4158 views |Complete import, SCN/UI/PNG/TLG/PIMG edits, ZIP/refusal |

Each scope required explicit source fingerprints, active/shadow/missing-demo classification, typed visible fields rather than all binary strings, full-resolution frames/alpha/dependencies, byte-identical no-op, independent changed-text/image reparse, preserved addresses/IDs/unknown data, complete native groups, and no partially published failed exports. Synthetic tests/licenses/distribution exclusion of game assets remained mandatory.

## Integration checkpoint — 18 October 2026

The environment was synchronized with uv sync --locked --all-extras; research-only libraries were excluded and manifest/lock requirements agreed. Sixty-seven Naninovel/32 public-SDK tests, Ruff across six changed families, lock validation passed. This targeted deployment regression was not a rerun of full application CI; other corpus evidence remained in family reports.

Historical source/live catalogs reported 28 families/41 profiles, SDK 2.17.0, all then-readable/writable. Public packages included code/schemas/required notices, excluding game data, runtimes, secrets, private reports. Managed restart followed a zero-active-operation check; ready health/verification logout were recorded without resetting accounts/settings.

Island's editor remained available and all 43718 rows—including source, target, identity, order, revision, status—retained the same digest. No test project entered user data. `.artifacts/native-third-wave/final-acceptance.json` binds family evidence/catalog/tests/rollout/dataset checks. It separately preserves the AliceSoft cleanup failure, functional success, and subsequent harness repair; denied deletions were not retried through another method.

## Remaining gates

Game runtime, fonts, text layout, branching, and saves remained deferred separate acceptance. Header recognition or internal round-trip did not prove complete-edition behavior. Earlier implementation provenance/transformation work grants no automatic clearance to current independent rewrites.
