# Gry3: extended graphics and dialogue formats

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Started on **22 October 2026** from the [580-test checkpoint](GRY3_STATUS.md) and DDLC/Katawa image profiles. Historical ZIPs and the default-disabled state remain immutable. See the [independent/local policy](LEGAL_AND_SOURCES.md).

1. **G00 type 1 and type 2 multi-region:** review primary format facts and licenses; add explicit variants without weakening type 0 or single-region handling. Preserve palettes, regions, rectangle metadata and stable layered views. Test no-op, edits, reparse, alpha, geometry, aliases, bounds and refusals. Then check 61 planetarian and 4,160 Rewrite G00 files in RAM, without publishing original pixels.
2. **Ren'Py compiled dialogue:** identify the exact historical RPYC variant and its source gate. Use bounded inert symbolic serialization; never use `pickle.loads`, `Unpickler`, marshal, eval, a decompiler, a game compiler or class/import execution. Admit only unambiguous dialogue fields and alias-safe edits preserving unrelated bytes. Reading alone does not qualify writing.
3. **Siglus/AQUAPLUS:** trace the structure, function and provenance of Scene, Gameexe, BIN, TEX and PCK. Do not equate every XOR or compression layer with DRM. No EXE-secret extraction or unresolved bypass.
4. **Profiles/host:** add versions, pins and new IDs only after qualification. If loose G00 exceeds 4,096 sources, add an explicit, independently tested SDK bound while retaining the 16 MiB metadata limit. Never skip images to conceal a limit.
5. **Acceptance:** perform independent review, generated tests, a small real-host flow and complete decode/no-op aggregates; verify unchanged source hashes, manifests, catalog and local ZIPs. Explicitly identify full-host/runtime checks that were not performed.

Encrypted Grisaia KIF and Saya NPK2 remain excluded. Private evidence: `game-plugin-rewrite-gry3-extended-20261022`. No plugins, assets, patches or game material were published.
