# Gry5 — local game investigation plan

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Date: 2026-10-23. Input: the maintainer's local `Desktop/gry5` collection,
16 numeric game/depot directories, each containing a numeric build directory.
This is an investigation of concrete editions, not a promise of full engine
support or permission to redistribute their assets.

## Sequence

1. Record file counts, extension totals, shallow directory layout, EXE version
   resources and bounded format headers. Do not execute a game or installer.
2. Identify the title and engine from multiple local indicators and primary
   public sources where needed. Numeric folder names alone are not Steam app
   identity or a VNDB ID; leave uncertain identities explicit.
3. Compare with current independent codec/profile packages and the existing
   source/format gates. Container, dialogue, graphics, writer and game-runtime
   coverage are separate results.
4. Exercise existing parsers only in their proven clear/unprotected scope.
   Use bounded read-only streams, metadata and hash sinks; keep private probes
   and receipts outside the source distribution. No full unpacking by default.
5. For new variants, document the exact unknown fields/transforms and required
   evidence before implementation. Do not guess writers, relocation or keys.
   Protected/unclear layers remain gated while independent work continues.
6. Publish a concise source-referenced status matrix with measured results,
   unsupported layers and the next practical implementation order. Record any
   optional VNDB ID only after title verification.

## Safety and acceptance

- Follow the [new-plugin standard](../NEW_GAME_PLUGIN_STANDARD.md) and
  [source/legal rules](LEGAL_AND_SOURCES.md). No borrowed implementation code,
  DRM bypass, activation changes or extraction of secret keys.
- Preserve original paths, sizes and timestamps; probes open game files only
  for reading. Rebuild tests, if a proven codec supports them, use bounded
  temporary output and independent no-op/hash checks. No installed game writes.
- Do not put game dialogue, graphics, fonts, archives or proprietary binaries
  into public plugins, tests or documentation. Test fixtures remain owned and
  synthetic. Do not upload game bytes to external AI or web services.
- Do not equate a recognized signature or archive listing with working
  translation. Report exact successful/failed members and bounded limitations.
- Private receipts: `.artifacts/gry5-research-20261023/`.

## Work allocation

| Group | Input directories |
| --- | --- |
| A | `1144301`, `1145031`, `1277941`, `1608291` |
| B | `1609232`, `2106841`, `2593371`, `315811` |
| C | `326481`, `421661`, `438131`, `629651` |
| D | `648581`, `745961`, `857451`, `888791` |

This adds the new collection without relabeling older source gates or migrating
existing projects. No release, plugin activation or user-data migration is part
of the initial investigation.

## Maintainer follow-up, 2026-10-23

Inputs are final. Per the explicit instruction to skip incomplete sets, exclude
`648581/3172023` (428: Shibuya Scramble) and `888791/3337603` (Sabbat of the
Witch) from further work on this collection. Preserve their read-only findings
and original files; do not delete, repair or keep requesting the same input.
The remaining 14 editions retain their own format/source gates. Symphonic Rain's
data-only depot is not excluded merely because it has no EXE.
