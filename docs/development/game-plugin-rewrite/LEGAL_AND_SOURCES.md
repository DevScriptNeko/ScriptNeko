# Legal and source-provenance gates for rewritten game plugins

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Recorded source review: **22 October 2026**, Poland/EU. This document states the rewrite's working policy and unresolved questions; it is not a legal opinion or guarantee for a game, translation, patch or publication. Translation into English does not renew the date of that legal review. A public GitHub repository alone grants no rights to its contents.

Scope: independent engine plugins/edition profiles and local reading, editing and rebuilding of user-supplied files. No DRM, activation, entitlement or access-control bypass; no games, assets, closed code or improperly licensed copied implementations. This policy is narrower than an analysis of all possible statutory exceptions.

## Recorded legal sources

The Polish act distinguishes protected program expression from ideas and principles (Article 74). Observation, study and testing by an entitled user during authorized operations are addressed in Article 75(2)(2). Code copying or translation of its form for interoperability requires separate analysis of Articles 75(2)(3) and 75(3). Article 76 invalidates agreements contrary to the relevant Article 75(2)/(3) exceptions; Article 75(1)'s intended-use provision has a different contractual qualification. Article 77 excludes, among others, the general private-use exception of Article 23 for programs. Article 2 covers derivative works, including translations. None provides blanket permission to modify any game or publish translations. [Consolidated act, Articles 2 and 74–77](https://eli.gov.pl/api/acts/DU/2025/24/text/U/D20250024Lj.pdf).

EU decompilation for interoperability requires an entitled user or action on their behalf, necessity, previous unavailability of needed information and restriction to necessary parts. Results may be used only for that purpose; disclosure to others requires interoperability necessity. It cannot justify substantially similar expression or other rights violations. Contracts, trade secrets and other rights require separate evaluation; the directive does not invalidate the whole user agreement. [Directive 2009/24/EC, Articles 5, 6 and 8](https://eur-lex.europa.eu/eli/dir/2009/24/oj).

The CJEU distinguished functionality, programming language/file format as such from protected program expression; this does not permit copying code/manuals, and other original elements may remain protected. [SAS Institute, C-406/10, operative part](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A62010CA0406).

At the recorded review, the consolidated text was published as 2025, item 24. Its PDF also reflected the announced 2026, item 1296 amendment. That amendment's Article 4 changes Article 22¹(3) and takes effect on 6 November 2026, after the review date, without changing the discussed Articles 74–77. [ELI consolidated record](https://eli.gov.pl/eli/DU/2025/24/ogl), [amendment/dates](https://eli.gov.pl/eli/DU/2026/1296/ogl), [amendment Articles 4 and 8](https://eli.gov.pl/api/acts/DU/2026/1296/text/T/D20261296L.pdf). Recheck amendments and effective dates before publication.

## Representation versus protection

An algorithm's name does not establish its legal function. Compression, permutation, XOR or encryption may represent data or control access/copying. Simplicity does not automatically exclude protection. Assess its purpose, operation in the actual edition and the proposed action's effect. Relevant Polish provisions include Articles 6(1)(10–11), 77¹, 79(6) and 118¹, with distinct conditions and consequences. [Act](https://eli.gov.pl/api/acts/DU/2025/24/text/U/D20250024Lj.pdf).

EU law separately addresses technical measures for programs and other works. Games may include independently protected graphics and audio. CJEU analysis addressed purpose, proportionality and actual uses; effectiveness need not be absolute. [Directive 2001/29/EC, recital 50 and Article 6](https://eur-lex.europa.eu/eli/dir/2001/29/oj), [Nintendo, C-355/12, paragraphs 23–38](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A62012CJ0355).

Implementation policy:

- Describe each transformation's input/output, purpose, knowledge source and relation to activation, access, licensing/integrity.
- Add no game-extracted keys, secret acquisition, entitlement bypass or EXE/DLL protection patches.
- Unresolved function pauses that operation/profile; independent UI, unprotected variants and synthetic tests can proceed.
- Purchase, local possession, offline operation or a DRM-free label never substitutes for evaluating the actual action/edition terms.

## Source gate before implementation

| Field | Required evidence |
| --- | --- |
| Identity | Official URL/repository, author, version/commit, files, review date. |
| License | Applicable exact-file text, SPDX, notices; explicitly record absence. |
| Intended use | Format documentation/observation/dependency/copied or adapted code; scope/decision. |
| Implementation provenance | Own behavioral specification, author, previously known implementations, tests. |
| Distribution | Project-license compatibility, source/notice duties, separate fixture rights. |
| Outcome | Admitted scope, unresolved questions, reviewer/date. |

Public code, SOURCES.md, attribution comments or an old plugin license do not prove complete provenance. Verify the source commit/files; unlicensed code is not accepted for copying. Repository licenses may exclude bundled samples/dependencies/adapted fragments.

New names/syntax do not prove independent authorship. Record prior exposure; do not claim formal clean-room without actual separation of analysis/implementation. Transfer verified behavioral specifications, not old functions, tables, comments or fixtures. Deliberate open-source reuse requires an explicit prior licensing decision and adaptation attribution.

## Tests, research and publication

Default fixtures are generated original text, names, images/parameters. Publicly downloadable games/free demos are not automatically redistributable fixtures. Public samples need demonstrated copying/modification/redistribution permission and provenance manifests.

Local tests on legally used installations stay outside repository/releases. Reports may contain versions, hashes, counters/results, not scripts, assets, code extracts/secrets. Research acceptance is not publication permission for decompilation results, rebuilt game files or content-bearing patches. Audit ZIPs, Git history and CI artifacts too; moving old files does not remove history.

Research, independent implementation, local tests, plugin publication and translation/patch publication are separate decisions with their own evidence/scope. A local plugin promises no output redistribution rights.

## Optional VNDB references

Profiles may include manually verified optional `vndb_id` (`v…`) and `vndb_release_id` (`r…`) fields, plus a link. Visual-novel identity does not identify the file edition or establish compatibility; absence cannot block local parsing. Engine identification does not fetch metadata; this review made no data-endpoint or user-account calls.

At the recorded review, [Kana usage terms](https://api.vndb.org/kana#usage-terms) specified free noncommercial use with separate data licensing, not automatic commercial-service permission; limits were 200 requests per five minutes and one second of execution per minute. Future enrichment needs separate scope, caching, rate limits and a review of current terms.

[VNDB data license §4](https://vndb.org/d17#4) identifies ODbL for the database and DbCL for individual contents, with exceptions: anime data uses CC BY-NC-SA 4.0; images and visual-novel/character descriptions may have separate terms. Do not bundle them by default in profiles, tests or plugin documentation. Site-code licensing is separate.

Public metadata export/use requires attribution and license review and, for derived databases, share-alike/data-availability analysis. ODbL does not automatically license the entire app or grant all image rights. [ODbL 1.0 §§2.3–2.4 and 4](https://opendatacommons.org/licenses/odbl/1-0/), [DbCL 1.0](https://opendatacommons.org/licenses/dbcl/1-0/).

## Per-edition unresolved facts

Record authorization to use the copy, publisher/store/version/language, license terms, engine/format variants, each transformation's function, admitted editing/rebuild method and fixture provenance before real-edition support. Folder/file names alone establish none of these. Before publication separately review rights for every distributed file. One unknown edition does not stop independent documented SDK/profile-design/generated-fixture work.
