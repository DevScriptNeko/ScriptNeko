# Windows dependency closeout and HTML manual

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-10-26. Follow-up to the scoped offline candidate acceptance and GNU
runtime source capsule. Historical receipts stay unchanged.

## Work order

1. Bind the Windows NumPy/OpenBLAS DLL to the official wheel and independently
   verify its PyPI attestation, signer identity and artifact digest. Record what
   publication provenance does and does not establish about compilation.
2. Inspect the hash-pinned official Rtools installer without executing it.
   Identify packaged GCC and winpthreads components, retained copyright notices,
   source/build references and any mutable package-update boundary.
3. Assess the applicable distribution route. Eligible combined target code under
   GCC Runtime Library Exception 3.1 differs from separately shipped GNU runtime
   objects. Do not require a bit-identical rebuild merely to manufacture a legal
   gate, and do not infer permission from a short BSD package label.
4. Retain the actual required notices and source/build material. Extend the
   capsule's reproducible verifier and release-material checks so removal or
   replacement of reviewed material fails verification. Avoid changing sealed
   runtime binaries unless evidence requires a separately reviewed replacement.
5. Update the English Markdown manual for Madman, first-run setup and recovery,
   six palettes, fifty interface languages, server deployment and the unified
   offline package. Correct current instructions; keep dated audit history.
6. Generate a local static HTML manual from that same navigation and Markdown.
   Include accessible responsive navigation, table of contents, search, offline
   assets and light/dark ScriptNeko styling. No hosting or publication is part of
   this repository task.
7. Check generator escaping, URL handling, links, deterministic output and real
   desktop/mobile browser behavior. Bind final source, reviewed material and
   generated pages in a dated report. If a new release ZIP is produced, give it
   fresh matching acceptance rather than relabeling the older candidate.
8. Added by the user during closeout: give the Windows EXE the existing logo as
   its icon and a branded startup splash. Normal startup hides the console;
   actual readiness, failures and explicit CLI/reset commands remain observable.
   Use a native/standard-library implementation without new runtime libraries.
   Keep the optional PowerShell wrapper under the technical launcher directory;
   the EXE is the ordinary Windows entry point. Verify captured CLI output,
   exit codes, isolated first-run startup and the actual Windows splash.

## Acceptance criteria

- Explicit dispositions for each previously open Windows provenance issue,
  supported by immutable primary evidence and file hashes.
- Required notices/source delivered and verified; unknown facts remain unknown.
- No universal legality, ownership, security or future-release guarantee.
- No user database, installed game, API key or paid model call used as a fixture.
- One maintained English Markdown source and generated HTML that works offline.
- Current feature instructions distinguish measured behavior from experimental
  provider billing bounds, linguistic review and platform support limits.
- Local checks and browser receipts identify the exact artifacts tested.
- The splash uses real startup milestones and readiness, never invented
  percentage completion; secret-bearing setup output is not persisted in logs.

## Parallel ownership

- GNU Windows capsule, its verifier and capsule allowlist: provenance worker.
- English manual content and navigation: manual worker.
- Static HTML generator, assets and focused checks: site worker.
- After completing provenance, Windows native splash/icon launcher: provenance
  worker, coordinating the package's source contract with the guard worker.
- Release decision, dated closeout report, integration and packaging: root.

Workers coordinate shared allowlist and final freeze changes. Broad historical
audits are references, not tests silently rerun against a different source tree.
