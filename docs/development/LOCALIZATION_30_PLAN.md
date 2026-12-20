# Thirty UI languages

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Status: all 30 host languages and eight first-party plugin catalogs are complete
and published. Structural checks, focused Windows browser tests and Linux CLI tests passed.
Native-speaker review remains a separate linguistic quality step.

## Scope and audit

The user selected prioritization by total speakers while preserving English,
Polish and Korean. Related varieties are consolidated into a written UI standard;
this is a practical 30-locale selection, not an exact demographic ranking.

Before translation, the existing locale checker and literal/usage audit both
passed. Recorded evidence is in
`.artifacts/madman-planning-20261025/locale-audit/`.

| Finding | Result |
|---|---|
| Host English / Polish | 3,881 messages each; complete |
| Host Korean | 850 messages; 3,031 missing |
| Confirmed unused / missing references / parse errors | 0 / 0 / 0 |
| Dynamic messages | 406 retained through 79 dynamic patterns |
| First-party plugins | 139 messages across eight plugins; English and Polish complete, Korean absent |
| Literal candidates | 34 possible UI literals reviewed: three findings corrected; 31 identifiers, brands, units or non-UI fallbacks retained. Error-text candidates were reviewed by consumer, not automatically deleted |

Removing the requested installer promotion removed its final UI consumer and
the `gamePatch.createdWith` key from English and Polish. The resulting host
source has **3,880 messages**, with **3,030** Korean messages missing. Runtime
patcher promotional text/button were removed too; source/license controls remain.

The full task now requires 107,790 new host translations and 3,892 first-party
plugin translations: **111,682 actual message translations**. There are 251 new
catalog files, plus completion of the existing Korean host file. SDK example
plugin catalogs are separate author examples, not installed first-party UI.

## Selected written locales

| Code | Language | Direction |
|---|---|---|
| en | English | LTR |
| zh-Hans | Chinese, Simplified written standard | LTR |
| hi | Hindi | LTR |
| es | Spanish | LTR |
| ar | Modern Standard Arabic | RTL |
| fr | French | LTR |
| bn | Bengali | LTR |
| pt | Portuguese | LTR |
| id | Indonesian | LTR |
| ur | Urdu | RTL |
| ru | Russian | LTR |
| de | German | LTR |
| ja | Japanese | LTR |
| pcm | Nigerian Pidgin | LTR |
| mr | Marathi | LTR |
| vi | Vietnamese | LTR |
| te | Telugu | LTR |
| sw | Swahili | LTR |
| ha | Hausa | LTR |
| tr | Turkish | LTR |
| pa-Arab | Punjabi, Shahmukhi written standard | RTL |
| tl | Tagalog | LTR |
| ta | Tamil | LTR |
| fa | Persian | RTL |
| ko | Korean | LTR |
| am | Amharic | LTR |
| th | Thai | LTR |
| jv | Javanese | LTR |
| it | Italian | LTR |
| pl | Polish | LTR |

Chinese Traditional and Punjabi Gurmukhi are not claimed to be covered by those
different written standards. Existing native installer/README catalogs have their
own documented target-language/English fallback policy; expanding those is not
silently implied by adding host JSON files.

## Translation and integration

1. Freeze the English key set. Stage genuine translations outside runtime
   discovery, under `.artifacts/localization-30-work/`.
2. Preserve valid existing translations. Reuse translation memory only for exact
   identical English source messages with unambiguous existing translations.
3. Translate UI text, preserving keys, product/API names, code, markup and exact
   named-parameter sets. Use concise natural wording; do not fill gaps with
   English sentences, automatic transliteration or pseudo-localization.
4. Complete the host and all eight installed first-party plugins for each
   language before publication. Plugin catalogs preserve their existing
   namespaces and package-local files.
5. Validate strict UTF-8/JSON, metadata/filename, direction, duplicate keys,
   complete key parity, parameters, message lengths, forbidden controls and
   catalog diagnostics. Report identical-to-English messages for review;
   product names and technical literals can legitimately remain identical.
6. Update tests that assumed exactly three bundled locales or intentionally
   incomplete production Korean. Keep fallback testing in disposable fixtures.
7. Exercise public language discovery/selection and selected-plus-English payloads.
   Smoke-test representative Latin, CJK, Indic and RTL layouts; do not claim every
   screen or font configuration has been visually reviewed.

Existing registry discovery already supports new schema-v1 catalogs and direction
metadata. Adding a language should not require a separate application build.
Linguistic/native-speaker review remains a distinct quality gate; structural
completeness is not proof that every translation is idiomatic.

## Completed validation

The runtime contains **one host JSON per language** in `locales/`. Each installed
plugin retains its own small namespaced catalog in the package's `locales/` directory.
Message counts describe text entries inside these JSON files, not separate files.

| Check | Result |
|---|---|
| Host catalogs | 30 × 3,880 messages; no missing or empty translations |
| Plugin catalogs | 30 × 139 messages across eight plugins |
| Runtime total | 270 JSON files; 120,570 message entries |
| Catalog/runtime assembly | Strict UTF-8, duplicate keys, schema, direction, exact key and parameter parity, markup and language variables passed |
| Final usage audit | 0 missing references, parse errors, diagnostics or confirmed unused keys; 3,474 direct and 406 dynamic keys retained |
| Browser registry and races | 16 Node tests passed against the final 30 catalogs on Windows and Linux |
| Python localization, usage and security | Windows: 22 passed, one symlink capability skip. Linux: all 23 passed |
| Representative layouts | Eight Chromium cases passed: German, Chinese, Japanese, Hindi, Tamil, Arabic, Shahmukhi Punjabi and Amharic; light/dark at desktop and mobile widths |
| Existing semantic browser cases | Nine passed: three cases each in Chromium, Firefox and WebKit; language switching preserves unsaved user text and accepted selection after network failure |

Arabic, Tamil, Chinese and Amharic desktop screenshots were also visually
reviewed. This is representative layout coverage, not a claim that every screen,
OS font configuration or translation has received native-speaker review. No
application API key or paid translation-provider call was used.

Evidence: `.artifacts/madman-planning-20261025/FINAL-30-CATALOG-VALIDATION.json`,
`locale-ui-smoke/report.json`, `locale-ui-smoke/semantic-report.json` and the
per-language publication receipts under `.artifacts/localization-30-work/`.
Current-source Linux CLI evidence is `linux-current30/COMPOSITE.json`; its first
usage-check attempt lacked Node on PATH, then the complete affected group passed
with the existing runtime directory configured. This does not add Linux GUI or
full-release coverage for the expanded catalogs.
The private final validator initially assumed English/Polish plugin key order;
that unsupported ordering requirement was corrected to exact key-set parity.
Runtime JSON objects do not require English source ordering.

The requested installer promotion was removed from source and the rebuilt
bundled Windows patcher executable. Source/license notices remain. Its build,
embedded-source validation and actual `--help` smoke receipts are under
`.artifacts/madman-planning-20261025/patcher-without-promotion/`.

## Parallel audit boundary

The ongoing Linux functional audit and its scheduled WebKit/overlay followups
remain on their immutable pre-localization Native snapshot. New catalog and
installer changes are checked separately. Old passes are never relabeled as
executions of the expanded 30-language source.
