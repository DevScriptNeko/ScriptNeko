# PJADV plain PAC2 and a bounded EPA subset

SPDX-License-Identifier: GPL-3.0-only

Source/function review completed 28 October 2026 before implementation.

The primary format references are the original GARBro author repository at
commit `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0`:

- [ArcGameDat.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Pajamas/ArcGameDat.cs)
  has a per-file MIT notice, copyright morkt 2015. PAC2 uses a 12-byte signature,
  little-endian count, fixed 32-byte names, then offset/length pairs relative
  to the end of the directory. Ordinary resource transport is plain. A distinct
  `textdata.bin` path is described as encrypted and uses a transform; this plugin
  neither performs that transform nor exposes scenarios as editable dialogue.
- [ImageEPA.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Pajamas/ImageEPA.cs)
  has a per-file MIT notice, copyright morkt 2015. It describes image dimensions,
  colour layout, optional offsets, palettes and a bounded literal/backreference
  compression grammar. The admitted subset is mode 1, zero reserved bytes,
  24-bit BGR or 32-bit BGRA planar channels. Other modes, indexed/16-bit images
  and unknown framing remain excluded. A new independent writer uses literal
  runs only, retains the exact native header and requires identical geometry.
  This is ordinary image compression and channel layout, with no key, account,
  licensing check, executable dependency or protection operation.
- The repository [LICENSE](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/LICENSE)
  states MIT, copyright morkt 2014–2020. The per-file notices were checked
  separately. Only structural facts informed this independent GPL-3.0-only
  implementation and owned synthetic fixtures. No upstream implementation,
  executable, sample or game bytes are copied, adapted or distributed.

The decoder rejects zero-progress tokens, invalid backward distances,
overruns, truncation, trailing bytes and excessive dimensions/allocations.
Native no-op/equal views return the original bytes. Changed images retain the
native header and all nonselected archive resources. Full source SHA-256 pins
the local edition; successful format checks are not an in-game test.

Local episode 2 metadata contains three repeated native EPA names, each in
two distinct records. The public host requires portable unique member names.
An explicit ordinal-collision variant therefore adds a public directory prefix
only for colliding records. This is a host-side path projection, not a native
format transform: the entire original flat name table is retained verbatim,
including duplicates, and operations address records by validated ordinals.
The strict unique-name variant still refuses the same directory. Projection
does not claim how the game resolves duplicate native names at runtime.

Local profiles cover qualified graphics only. Scenario structures, textdata
transformation, animation/BNM/DEF semantics, audio/video, fonts, compositing and
game runtime acceptance are outside this contract. The separate profiles and
plugin contain no original assets. Their license grants no rights to publish
original game content or a translation.
