# Higurashi Onikakushi — independent data profiles

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This **data-only** SDK 2.20 package has no Python entrypoint, executable code,
network service, game script, original image or key. Install/enable the separate
`vn_mgscript` codec package to resolve its pinned codec references.

It covers the explicitly fingerprinted Windows files observed under the user's
`310364/21529573` edition. Folder names are evidence of this local selection,
not a guarantee about all releases or storefronts. Two profiles keep scopes clear:

- **Loose PNG:** 538 CG/CGAlt files. All originals decoded and had byte-identical
  no-op output; a local in-memory pixel edit re-decoded exactly. Game files were
  not overwritten. This does not cover Unity textures/bundles or fonts.
- **English source literals:** 42 plain script files, 18,156 extracted literals.
  No-op passed for all; the first literal in each of 40 nonempty documents was
  replaced with owned synthetic text in memory and re-parsed. The other two
  sources had no selected dialogue. Comments, flow and other language fields
  were retained.

**Compiled MG is not rebuilt.** Source-text export is useful for source-level
localization, but does not promise that the installed game will use those edits
without a separately verified compilation workflow. Running the modified game,
font glyphs, full scene navigation and complete native dialogue installation
remain unverified. The profiles' names and descriptions state these limitations.

The recipe contains relative file names, SHA-256 fingerprints and codec choices,
not asset contents. An unknown edition fails fingerprint/preflight checks rather
than being silently treated as the tested build. Codec versions are pinned.
Both profiles use canonical `vndb_id: v67`, verified on 2026-10-22 using the
official [VNDB game record](https://vndb.org/v67) and its official Onikakushi
releases [r37233](https://vndb.org/r37233) and [r147305](https://vndb.org/r147305).
Those Windows releases explicitly map Onikakushi to a partial release of
Higurashi Question Arcs, `v67`. This game identity is distinct from a storefront
or release ID and does not identify the exact local build. Only titles, IDs
and release links were requested from Kana; no descriptions/images were
downloaded. Prefill makes no metadata request until the user chooses Download data.

Private local results: `.artifacts/game-plugin-rewrite-20261022/higurashi-loose-verification.json`
in the development workspace. No original or derived game assets are included
in this package or in published synthetic tests. Publication still requires the
source/license/protection review in the host's `LEGAL_AND_SOURCES.md`.
