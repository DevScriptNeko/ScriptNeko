# Katawa Shoujo: separate dialogue source locales and standard graphics

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Own inert data package 1.0.0, SDK 2.20, disabled by default. Select the installed game root. Requires `vn_renpy_container` 1.3.0. Build 22296932 uses the qualified RenPy 6.16.5.525 unlocked dialect.

Choose the English loose-dialogue recipe for the original/default text: 22 nonempty files, 31,042 projected direct-literal fields, all editable in the tested local build. Ten zero-unit default files are omitted. Other recipes each select exactly one named translated source component; they do not combine different language dialogues in one selection. Existing language-pack files are optional choices. They do not switch the game's runtime language or automatically rewrite other packs.

Each recipe also includes 1,646 PNG/JPEG images qualified by the separate graphics profile: 1,641 in data.rpa and five in lang-pl.rpa. A shared packed source merges disjoint literal/image rules only when its complete fingerprint and archive codec are equal. Unselected records remain verbatim.

These are direct literal fields and fixed-geometry images, not all Python-generated text, speaker definitions, scripts, media, UI expressions or font coverage. Protected control tokens, including literal percent signs, named string substitutions and zero-width spaces, must remain unchanged and in order. Unsupported controls and opaque aliases remain readable and refuse changed export. Across the 11 locally tested source-language recipes, every projected direct literal is editable; dynamic text is outside that count. PNG/JPEG geometry and representability restrictions apply. No game runtime, decompiler, compiler, locks, EXE secrets or original resources are included. Store/distribution is unverified. No changed game was executed.

See [RPYC facts](../../../../docs/development/game-plugin-rewrite/RPYC_SOURCE_FACTS.md) and [batch results](../../../../docs/development/game-plugin-rewrite/GRY3_EXTENDED_STATUS.md).
