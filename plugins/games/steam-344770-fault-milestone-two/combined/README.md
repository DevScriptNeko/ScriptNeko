# fault - milestone two side:above — qualified graphics and selected scenarios

Experimental data-only profile; disabled by default. Enable this profile and the separately installed `vn_renpy_container` 1.8.0 provider. Later providers are compatible only if they retain the pinned codec contracts.

This profile combines exactly the original previously qualified graphics rules with 2 explicitly named scenario members (3960 editable units). All 2381 images and scenario members are selected by full SHA-256 source fingerprints and explicit rules; unrelated data, fonts, audio, unsupported image formats and other scenarios are outside scope. JPEG edits may be refused when exact pixel representation is impossible. No game resources or keys are included.

Graphics and dialogues were independently qualified on the local source edition using the historical variant label. The current label records a locally observed 6.99.13 release string; the exact runtime build is unverified. The combined profile is supported by an owned synthetic host test, including an image and dialogue edited in the same archive; synthetic results are not a runtime acceptance test. Exact source hashes were rechecked with all source handles pinned in one window. No game was executed. The loader, external integrity checks, fonts and complete localization are unverified; keep backups and verify any patch separately.

## Complete selected native-host verification

Version 1.0.0 was verified across every asset selected by this exact
recipe: 2 native dialogue documents,
3,960 editable fields, 3,960 native actor links,
and 2,381 images (2,466 decoded views).
Every one of the 3 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (2 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native actor links retain source aliases. They do not establish a display-name
or VNDB identity mapping.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.
