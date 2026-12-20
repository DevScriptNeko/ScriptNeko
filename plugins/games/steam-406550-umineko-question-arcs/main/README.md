# Umineko Question Arcs — English profile data

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This is an inert JSON package, separate from the engine plugin. It has no Python,
JavaScript, host-service requests, state, secrets or bundled game files. It uses
ScriptNeko SDK 2.20.0 and pinned `vn_ponscripter` codecs 1.0.0.

The single profile covers the locally observed Windows Steam installation
`406551 / 2540606`, identified as
[Umineko When They Cry - Question Arcs](https://store.steampowered.com/app/406550/).
Input is only the original plain UTF-8 `0.utf` with SHA-256
`9ef6a9f08b03eac8ef24ceb839f0083c2739dbb403d2fde33f838b994298f937`.
Different scripts/builds require another reviewed profile or profile version.
Canonical `vndb_id: v24` was verified on 2026-10-22 against the official
[VNDB record](https://vndb.org/v24): its official English title is
"Umineko When They Cry - Question Arcs". The read-only Kana request selected
only IDs and titles, with no description or image. This is game identity,
not a claim about an exact release or additional supported content. Prefill
does not fetch metadata; the user must explicitly choose Download data.

Enable both this data package and `vn_ponscripter`, then select the profile and
provide `0.utf`. The host prepares translated output separately. The original
installation was not changed during verification.

The explicit `umineko-wh-en-v1` dialect handles English `langen^` lines with one
`textgosub` label binding. Primary public WH engine sources confirm that `langen`
selects English and `langjp` selects Japanese; they are built-in engine commands,
not copied game macros. Japanese lines, command arguments, existing controls and
all other source bytes are retained. Keys use physical line and control position;
empty replacement removes that prose span while remaining keys stay stable.

Local structural verification: 39,814 selected English lines, 67,347 prose spans,
byte-exact no-op. Changed-text tests are separate from runtime verification.
NSA graphics, compressed NSA method 4, arbitrary UI strings, speaker semantics,
font coverage, text layout and acceptance by a running game are not certified.
No game was run and no DRM, activation or executable was changed.

Format/source provenance is in the engine's README and the repository's
`docs/development/game-plugin-rewrite/PONSCRIPTER_FORMAT_FACTS.md`. This profile
contains names, independent configuration and a fingerprint, not dialogue or
images. Its license does not grant rights to distribute game content or a
translation. Edition/EULA and Polish/EU legal questions remain separately scoped;
there is no blanket legal guarantee.
