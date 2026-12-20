# AQUAPLUS compact TEX: qualification follow-up

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: 23 October 2026. Scope descriptor `0200000000001002` in clear previously admitted SDAT, build 1151451/6150670. This does not qualify a new codec; existing `texture.py` and profiles remain frozen. [Policy](LEGAL_AND_SOURCES.md).

## Planned gate

Review the earlier five-repository evidence, distinguish Steam/PS3/Vita/older engines and seek additional primary exporter/engine/rendering-format sources with exact pins/licenses/provenance. Require explicit descriptor→pixel format/channel order/alpha/tiling/mipmap/palette/bounds evidence. Width×height equality or a plausible image is insufficient. Only after that gate admit a separate independent module/generated vectors, strict parser/refusals, exact no-op and reread writer. Never execute third-party tools. Local in-memory proof requires hashes/stats before/after; no fonts/EXE/game writes/uploads. If unresolved, finish the bounded search and retain non-support rather than guess.

## Starting facts

The earlier 305 non-font prefixes were not 305 recognized images. Three later 16-byte samples share the descriptor, LE32 at offset 8 equals member length minus 16, and LE16 dimensions at offsets 12/14 whose product equals payload length. Pixel interpretation remains unproven. [Earlier facts](SIGLUS_AQUAPLUS_SOURCE_FACTS.md).

## Search outcome

**Pixel format remained unknown; no compact TEX decoder/writer was added.** Six additional repositories failed to establish the mapping. Only public sources were read; new game reads/transforms/tool runs/game writes/uploads were zero. Private `compact-tex/source-review.json` retains URLs/full pins/hashes/sizes, not implementation copies.

| Source | Evidence/limit |
| --- | --- |
| ThiagoKrz Uta-MoT e34d58dc and MoD e3777c12 `tex_tool.py` | No established root/per-file license at pins. Authors cite AquaPlusEditor; both describe 32-byte Texture/RGBA/LZSS, not compact-descriptor dispatch. No code/font writer/EXE patch adopted. |
| hokejyo SDAT-Unpacker ecab5edd | MIT, hokejyo 2022. Outer SDAT only, not pixels; not executed. |
| AGraber Resolution-Hook 9d98d3e9 | MIT, Adrian Graber 2022. Steam render structures establish D3D11/render targets, not file parser/descriptor mapping. No hook/library/runtime adopted. |
| autch aquaplus_gpl 4670ec4c | Root GPLv2 mirror claims publisher-source-disc origin; linked official site did not respond. Older ToHeart2 / Tears to Tiara BMP/D3D8 interfaces do not establish Steam compact TEX; publisher origin not independently renewed. No code/binaries adopted. |
| Scarlet 8d9e9cd3 | Main MIT with separate dependency notices. STEX is Atlus, TEX is Capcom; no AQUAPLUS handler. Shared extension proves no compatibility; no dependency adopted. |

Microsoft documentation also rules out inferring pixels from size: BC2/3/5/6H/7 use 16 bytes per 4×4 block, matching 8 bpp for dimensions divisible by 4. DXGI enum 2 is 128-bit FLOAT, not proof that the candidate's first word is a DXGI identifier. This is missing mapping, not evidence of protection/corruption.

Next evidence must come from a specification/exporter author for this exact Steam variant and cover all fields above. A generic DDS decoder or trying several visual interpretations cannot close it. Repeating the same negative search has no basis. A separate safe scope is explicit ordinal raw-SDAT record identity: [plan](SDAT_ORDINAL_PLAN.md).

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: tex_tool.py](https://github.com/ThiagoKrz/Uta-MoT-PT-BR/blob/e34d58dcfbae79be5ca98bb7aa360a09e92950ab/tools/tex_tool.py)
- [Source 2: tex_tool.py](https://github.com/ThiagoKrz/Uta-MoD-PT-BR/blob/e3777c12a5ee6b5e386eaa56360c9d3ca1857c05/tools/tex_tool.py)
- [Source 3: ecab5edd24841639db79802b98950eb1a37356f4](https://github.com/hokejyo/Utawarerumono-SDAT-Unpacker/tree/ecab5edd24841639db79802b98950eb1a37356f4)
- [Source 4: hooks.cpp](https://github.com/AGraber/Utawarerumono-Resolution-Hook/blob/9d98d3e95813f69cff41b38614a734d09305fb61/hooks.cpp)
- [Source 5: 4670ec4c8d8465e13d0b9cba53c87c5272f60a7a](https://github.com/autch/aquaplus_gpl/tree/4670ec4c8d8465e13d0b9cba53c87c5272f60a7a)
- [Source 6: 8d9e9cd34f6563da4a0f9b8797c3a1dd35542a4c](https://github.com/xdanieldzd/Scarlet/tree/8d9e9cd34f6563da4a0f9b8797c3a1dd35542a4c)
- [Source 7: texture-block-compression-in-direct 3d-11](https://learn.microsoft.com/en-us/windows/win32/direct3d11/texture-block-compression-in-direct3d-11)
- [Source 8: ne-dxgiformat-dxgi_format](https://learn.microsoft.com/en-us/windows/win32/api/dxgiformat/ne-dxgiformat-dxgi_format)

