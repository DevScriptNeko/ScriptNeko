# First native-engine wave — historical implementation record

Work started 15 October 2026 from [Steam analysis](STEAM_ENGINE_ANALYSIS_2026-10-15.md). This summarizes former implementations later archived/replaced, not current support. See [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md), [rewrite status](../development/game-plugin-rewrite/STATUS.md), [historical queue](NATIVE_ENGINE_QUEUE.md). Full journals remain in the maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Foundation and five families

The first wave introduced public SingleFileArchiveCodec without fake ZIPs, exact no-op/state/hash checks, explicit relative source paths, native multifile package streams, and inert strict JSON. At that checkpoint SDK 2.13 used 4096 physical sources/16 GiB total/32 MiB metadata; later SDK versions have their own limits. Public raster handling added BMP alongside PNG/JPEG/WebP with exact representability/full-resolution tiles. Plugins received no host paths.

| Family / edition | Historical completed scope |
|---|---|
| Tyrano / amehazu | Lossless KS V5, explicit English HTML/UI fields, characters, native graphics; JavaScript stayed inert.393 sources/84 400 827 bytes, 27 KS workspace scripts, 16 visible documents, 282 graphic previews. Unicode/PNG edits changed exactly two files. |
| NScripter/Ponscripter / Narcissu | NSA/NBZ, explicit UTF-8 branch, choices/subtitles, BMP, existing Unicode-font profile. Five sources/337 427 480 bytes, 7266 units, 664 graphics; Polish text/BMP edits, untouched archives/movie retained. |
| VN Maker / Sunflower Pie | Inert JSON wrappers/reversible data/PNG preparation, active localization layer, characters/UI, unchanged UID/LCID.399 sources/71 642 085 bytes, 28 documents, 662 units, 216 graphics; four edited files. |
| YU-RIS / NEKO-NIN Demo | YPF500 hashes/64-bit offsets/COW aliases; E-Ris TXT controls/encoding.11 archives/11980 members, 9832 image entries/4900 unique PNG no-op; 1281 text-unit edits. Full host 19 sources/890 439 794 bytes, five text documents, 9835 views; two edited archives. |
| SakanaGL / RicaMode | Atomic index/store/manifest groups, corrected offsets/sizes/MD5, KS/FAFA/UI schemas. Six files/567 560 646 bytes, 60 documents, 1083 units, 262 graphics; all 1303 members verified, four physical files/eight members changed after six texts/PNG/WebP. Damaged _ExtraScene.sk remained explicit passthrough. |

## Evidence and integration findings

A 257-loose-source HTTP resume/workspace/export/project-ZIP/restore check passed. A three-file group passed import/export/restore and atomically refused incomplete/bad-checksum inputs. Real corpora used read-only originals/private work directories; synthetic fixtures alone were distributable.

Testing found/fixed a Windows status race while upload parts were removed after atomic source publication. Compact PUT acknowledgements removed quadratic scans; complete verification remained in begin/status/seal. Wizard language selection moved to Start to avoid forced en→pl before graphic import. Native intent/resume/original graphic versions bound to explicit languages; later metadata could not rewrite source provenance.

Historical closeout recorded 201 shared SDK tests, 230 plugin/host/intake/export tests plus three language regressions, 105 Node tests, strict TypeScript, 584-module architecture, 18 manifest loads, Ruff. These sets overlap and are not a new CI count. UI checked 300 loose files, eight native scenarios, six wizard-language scenarios, ZIP/native, resume/no-reupload/concurrent-configuration refusal. Language audit removed 23 unused keys while retaining dynamic MCP statuses. Managed registration then exposed 12 profiles/ready health and read-only Island access.

Private corpus evidence: `.artifacts/{tyrano,vnmaker,nscripter,yuris,sakanagl}-tests/`. Historical notices included the SakanaGL MIT attribution; no game data/runtime shipped in source packages. Current rewrites must independently meet provenance/protection/license gates.

## Limits

The six foundation/family stages completed format/host acceptance only. Game binaries/scripts were never run. Fonts, typography, branching, save compatibility, and other editions required separate tests. YU-RIS explicitly rejected CP932-unrepresentable Polish text; its Polish runtime support was not established.
