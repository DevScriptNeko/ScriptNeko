# Higurashi Ch. 5 — experimental loose source editing only

**This is not a game-ready patch.** The supplied installation has 65 loose TXT sources and 65 same-name compiled MG files. Whether this exact game build recompiles or loads changed TXT in the presence of those MG files has not been established. Editing or exporting the TXT files may have **no effect in game**. No game was executed and no compiled MG file was modified, regenerated or removed. The 07th-Mod [FAQ](https://wiki.07th-mod.com/Higurashi/FAQ/) describes script recompilation in its mod context; it does not prove this build's behavior.

Two disabled, data-only profiles select one language at a time. The EN variant admits 14,661 conservative source units, the JA variant 14,684, each from 57 precisely fingerprinted loose files; the other language and unselected code are retained. This filter may omit valid text and does not prove the complete game-control grammar. Languages are separate choices, not automatically aligned as bilingual entries. Requires `vn_mgscript_guard` 1.0.0 and SDK 2.20.0.

All 65 source files in each language passed byte-exact empty/equal no-op; each of the 57 positive files also passed one generated direct edit and fresh parse. One source file per language passed normal host import/no-op/edit/fresh import/shared delta, preservation outside the edited lexical span and preservation of the other language. Those bounded checks do not establish game runtime, font rendering, complete localization or redistribution rights.

The optional profile bundles only source fingerprints and selection rules under GPL-3.0-only. It contains no game text, graphics, font, compiled script or key. Store/build identity remains unverified. Do not remove the SHA-256 pins to force an unmatched edition.

## Local loader analysis (not a runtime test)

For the observed local installation, static metadata/IL analysis of `Assembly-CSharp.dll` (SHA-256 `170b232843d8da6027d69c4c3aa0131b6f50c3a07b8b2923a9e1b31d7efd37b0`) found that initialization compiles `StreamingAssets/Update` to `CompiledUpdateScripts`; script loading prefers those compiled updates and otherwise reads `CompiledScripts`. This profile exports only selected files under `StreamingAssets/Scripts`, which the observed initialization path does not compile. Its export to the current paths is therefore not a verified playable patch for this local installation and may have no in-game effect. This observation concerns the examined assembly and is not an in-game runtime test. The profile pins TXT sources but not the assembly; other builds or mods may behave differently.

A usable update-file export needs its own qualified source-to-output mapping, conflict detection and backup/rollback handling, followed by an isolated runtime test. Do not automatically move or overwrite existing Update or compiled files based on this observation.
