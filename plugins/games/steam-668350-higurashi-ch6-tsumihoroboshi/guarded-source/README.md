# Higurashi Ch.6 guarded source text

Experimental, disabled by default. Install and enable the separately staged `vn_mgscript_guard` provider 1.0.0. Choose one explicitly labelled English or Japanese source profile; each pins 50 local TXT files by SHA-256. It covers only conservative plain literals: other controls, markup, dynamic text and other files are excluded. The two profiles describe alternative source languages, not two separate games. No game assets are included.

Only source editing has been qualified. CompiledScripts and CompiledUpdateScripts are present but unsupported. It is unverified whether this installation will read modified TXT files; do not claim that an exported patch runs in the game. Compiler output, runtime behavior, fonts and complete translation are unverified. Back up your game before applying any result.

## Local loader analysis (not a runtime test)

For the observed local installation, static metadata/IL analysis of `Assembly-CSharp.dll` (SHA-256 `95286c56d376b9d4e77d5c7783a25b35ec74138882b1052ce13c6525ef56cf58`) found that initialization compiles `StreamingAssets/Update` to `CompiledUpdateScripts`; script loading prefers those compiled updates and otherwise reads `CompiledScripts`. This profile exports only selected files under `StreamingAssets/Scripts`, which the observed initialization path does not compile. Its export to the current paths is therefore not a verified playable patch for this local installation and may have no in-game effect. This observation concerns the examined assembly and is not an in-game runtime test. The profile pins TXT sources but not the assembly; other builds or mods may behave differently.

A usable update-file export needs its own qualified source-to-output mapping, conflict detection and backup/rollback handling, followed by an isolated runtime test. Do not automatically move or overwrite existing Update or compiled files based on this observation.
