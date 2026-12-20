# Rewrite+ G00 extent follow-up

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Started 2026-10-23, before additional local probes. Scope: the one previously
unqualified `_ik_ed_slc.g00`, not a change to any accepted G00 variant.

## Question and acceptance gate

The type2 size pair starts at byte609, declares 6,217,413 stored bytes and
32,402,552 expanded bytes, but the 18,618,032-byte file continues 12,400,010
bytes beyond the declared end. Its identity is bound by the prior private
SHA-256 receipt. Extra bytes alone establish neither a valid appended stream,
corruption nor a protection mechanism.

An image writer may be proposed only if a pinned primary source establishes
the purpose and extent of the extra range and bounded local structure checks
agree. Tolerant readers that ignore the range do not establish a writer
contract. An apparent magic signature, decompressor success or pixel-looking
output alone is insufficient. No truncation, blind suffix retention after
changed compressed length, guessed offset relocation or game execution.

## Planned checks

1. Recheck primary reader/writer descriptions from the existing source gate;
   inspect additional current G00 source descriptions only for format facts,
   with attribution, revision and license recorded before any implementation.
2. Confirm the prior source SHA/stat and the entire bounded outer header.
3. Read at most 4 KiB per structural probe, at declared and explicitly derived
   candidate boundaries; retain only lengths, integer metadata and hashes.
   Do not write image pixels or original payloads to any report.
   A bounded token counter may walk at most the native file's 18,618,032 bytes
   through 4 KiB reads, tracking only output length, flag count and backreference
   distance validity. It must not construct the expanded pixel buffer. A separate
   streaming hash pass confirms identity before and after the observations.
4. If primary facts identify a complete suffix/container structure, validate
   its exact arithmetic and references without rendering. Otherwise record the
   negative result and keep the existing byte-preserving opaque passthrough.
5. Send any new explicit variant contract for independent review before code.
   Existing image modules, manifests and profile bindings remain frozen.

## Data and legal boundaries

All game reads are local and read-only. No EXE, keys, fonts, network upload or
original resource outputs. Source research is independent format analysis;
foreign implementations are not copied, ported or linked. Existing rldev GPL
and GARbro MIT source notices remain factual provenance, not permission to
redistribute game resources. No claim of complete legal clearance is made.
Private receipts belong under
`.artifacts/game-plugin-rewrite-gry3-followup-20261023/g00-tail/`.

## Findings

The declared stream itself is structurally complete: the independent counter
consumed exactly 6,217,405 compressed payload bytes from offset617 through
offset6,218,022, producing the declared 32,402,552-byte count. All 2,694,549
backreference distances were valid at their use, with no token overrun. The
counter allocated no expanded pixel buffer. Thus the extra range is not needed
to finish this stream under the already established byte-LZ grammar. This
observation does not prove what the extra range means or whether the runtime
uses it.

The 25 region records and six additional bounded probes were inspected without
rendering. The 12,400,010-byte extra range remains unexplained. A few integer
sequences resemble very permissive image headers, as arbitrary binary data can;
none constitutes an independently framed, source-established suffix. These
candidates are explicitly untrusted metadata, not accepted nested images.
The complete source SHA-256 matches the previous receipt and its size, mtime
and file identity were unchanged across the two streaming hash passes.

### Primary sources revisited

| Pinned source | License evidence and relevant fact |
| --- | --- |
| [rldev `g00.ml`](https://github.com/eglaysher/rldev/blob/074c8b1aa81f3fe7ce71a36be3408082f3d4fc20/src/vaconv/g00.ml), SHA-256 `7bc5f695fb8c017393f933d4cb04ef367076a9c88c2a82ac22512daff860a60c` | Previously checked per-file GPL-2.0-or-later. Its type2 writer allocates the outer header and exactly one compressed body. Its recognition path intends to compare the declared size to the whole remaining file, although its high-byte expression contains a repeated-byte defect. Neither fact establishes an appended payload format. |
| [GARbro `ImageG00.cs`](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/RealLive/ImageG00.cs), SHA-256 `cb50d0cc89b9773f825eec098532ed789ffec9340b75fcee0ac3945a89bbb337` | Previously checked per-file MIT. Unlike types0/1, its type2 metadata path does not compare the declared stream extent to file length. Its decoder reads one declared compressed body. Reader tolerance gives no meaning or safe relocation rule for the remaining bytes. |
| [Jirehlov SiglusSceneScriptUtility `g00.py`](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/src/siglus_ssu/g00.py), SHA-256 `d52c88a69588947d9f0f75a651707680da62b0bdf7c3a4d473430ab2e6da3174` | [Pinned LICENSE](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/LICENSE), SHA-256 `cea860c42f72e57dfdd440f58786ee251c168480a8119566806d992580fc9e49`, declares Unlicense OR 0BSD. The type2 update path reconstructs one compressed body from the decoded layout and outer prefix; it does not describe or preserve a separate native suffix. Its no-change path retaining the original file does not establish changed-write safety. |

The newer GUI fork was found but has no repository license detected at its
reviewed revision `6210754a4a44502bdd3b8d3204938da8495f1771`. It is not an
implementation dependency or a source of adopted code. No reference tool was
executed against the game file. No source from these projects was copied into
the implementation, fixtures or plugin package.

### Decision

No new image variant is justified by these sources and observations. The
existing explicit opaque passthrough remains the correct contract: it preserves
every byte, while this source has no editable image view. The accepted 4,159
Rewrite+ images and existing frozen codecs are unchanged. The remaining blocker
is a primary description of the additional extent and its relationships to
the compressed body, not an incomplete byte-LZ implementation.

Private reproducibility receipts: `probe.py` and `structure-proof.json` in the
task's `g00-tail` artifacts directory. They contain only metadata, counts and
hashes. All original bytes stayed local and read-only; no image files, game
writes, game execution or uploads were produced. No assertion is made that the
unexplained extent is DRM or corruption.
