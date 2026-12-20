# Higurashi Ch.2 guarded source text

Experimental, disabled by default. Install and enable the separately staged `vn_mgscript_guard` provider 1.0.0. Choose one explicitly labelled English or Japanese source profile; each pins selected local TXT files by SHA-256. It covers only conservative plain literals: other controls, markup, dynamic text and other files are excluded. The two profiles describe alternative source languages, not two separate games. No game assets are included.

Only source editing has been qualified. CompiledScripts and CompiledUpdateScripts are present but unsupported. It is unverified whether this installation will read modified TXT files; do not claim that an exported patch runs in the game. Compiler output, runtime behavior, fonts and complete translation are unverified. Back up your game before applying any result.

## Local loader analysis (not a runtime test)

For the observed Chapter 2 installation, static metadata/IL analysis of the local `Assembly-CSharp.dll` (SHA-256 `e19435840404b32ef7fb4da48d8257ea00186d3d5b379ec9fd5ae38e5a7b3023`) found that initialization compiles source files from `StreamingAssets/Update` into `CompiledUpdateScripts`. Script loading prefers those compiled update files and otherwise reads `CompiledScripts`. The current profile imports and exports selected files under `StreamingAssets/Scripts`, and the observed initialization path does not compile that folder. Therefore exporting this profile to its existing paths is not a verified playable patch for the observed installation; changes may have no effect in game. This conclusion is limited to the statically examined assembly and was not verified by running the game. The profile pins TXT sources, not the assembly, so other builds and modifications may behave differently.

A usable update-file export needs its own qualified source-to-output mapping, conflict detection and backup/rollback handling, followed by a separately isolated runtime test. Do not move or overwrite existing Update or compiled files automatically based on this observation.
