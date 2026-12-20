# Tokyo Dark — qualified PNG graphics

This optional GPL-3.0-only package contains declarative JSON profile metadata only. It remains disabled by default, requires host SDK **2.20.0**, and contains no Python entrypoint, dependencies, game images, scripts, fonts, executable code or keys.

The closed local identity review identifies Tokyo Dark from package.nw/package.json and the HTML title, and observes an NW.js / Construct2-style application. This does not establish a scenario grammar or game-runtime compatibility. The app number is an association, not evidence of the store that supplied these local files. Both catalog platform and distribution are therefore `unknown`. Every listed source hash selects the qualified local resource edition; a different build requires separate qualification. No VNDB identity is guessed.

## Enable and use

Install and enable the separate optional `resource_loose_raster` **1.0.0** provider, then enable this profile and supply all **1797** listed native files with their original relative paths. The data-only profile does not activate executable dependencies automatically.

Each source pins `resource_loose_raster:single-file` **1.0.0** with `member_name` equal to its relative file name. Its sole image rule is that literal file name, escaped for case-sensitive fnmatch, and pins `resource_loose_raster:raster` **1.0.0** with explicit `format: png`. No format guessing, broad image glob or unrelated engine adapter is used. `profiles.json` is the complete exact-source hash list; no original file contents are included.

Import images to an owned native workspace, edit an existing PNG view at its native dimensions and export to a new output. The provider preserves native geometry, alpha and supported metadata; equal-frame and empty edits retain the original bytes. A native representation that cannot preserve an edit exactly is refused. Spatial atlas views remain part of one native file and are not separate original assets. Review the exported delta before use and keep originals unchanged.

## Qualified scope and limits

The complete proposed PNG subset contains **1797 native files** and **1800 spatial views**. Each file was freshly identified, fully SHA-256 hashed, decoded and exercised through actual empty-frame and equal-frame native no-ops. There were **0 refused PNG candidates**. Every original's full SHA-256, size, mtime and file identity matched before and after the closed run.

The actual filesystem host proof covered **one native image**, `package.nw/ground2-sheet0.png`, with source SHA-256 `ce87d836018988c755eb26010e7f6b28d398e007b53d202fb3db1da59b734474`. Import, byte-exact unchanged export, a native pixel/channel edit, fresh reimport and shared binary-delta reconstruction passed. This is a representative host subset; it is not a full-profile host import or game-runtime test. Qualification executed no game and used no user database.

Construct2/JavaScript scenario text, compiled or proprietary scripts, Chromium runtime PAKs, fonts, audio/video, executable code and full localization are excluded. No complete runtime, rendering, font or localization acceptance is claimed.

## Evidence and rights

Closed private evidence: `QUALIFICATION.json`, game `687260`; receipt SHA-256 `ce7958453fe4a5f6f02d7b1b6c518e94c104a2bce7577354a1d1ee686b3fd6f7`. Sorted relative-name/source-SHA ledger SHA-256: `a6aee1b22b6f3bf7a2e88a866c1cdd990ada5a248aaf42142c165db7f05dca48`. These receipts record qualification; source admission uses the individual hashes in `profiles.json`.

The provider's public SDK provenance and native raster limits are documented in `plugins/resources/resource_loose_raster/README.md`. This profile adds no parser implementation or dependency. The copied root `LICENSE` applies to this first-party profile metadata and grants no rights to redistribute original or modified game resources. Game-content rights and publisher/store terms remain separate.
