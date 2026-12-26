# HuneX HFA archives and Japanese CTD text

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Scope: explicit `hfa-1.0-opaque-v1`, UTF-8 directory names. HFA has a 12-byte
identifier, a little-endian 32-bit record count and 128-byte records: 96-byte
name, relative 32-bit offset, 32-bit length, 24 opaque bytes. Offsets are relative
to the end of the complete directory. Names, order, opaque bytes, gaps and old
payload extents are retained. Edits append; only selected offset/length fields
change. Empty or identical replacement mappings are byte-exact.

Facts reviewed **before implementation**, 2026-10-22:

- DaNike's own [format notes, outer archives section](https://forums.nrvnqsr.com/showthread.php/9708-Mahoutsukai-no-Yoru-HD-PC-file-format-deciphering).
- Alyinghood's [original HFA gist](https://gist.github.com/Alyinghood/71b6685ab0afa6d9dfb5edc220da0bc8),
  revision `8023aa5beb3571392c26f024d29e2f036141562d`,
  with explicit `SPDX-License-Identifier: MIT`. No code or prose copied.

The transport reuses ScriptNeko's own independently written fixed-directory
implementation; it imports no private plugin code or upstream unpacker.
This has no decryption, key recovery, EXE hooks, activation or access-control
logic. The archive codec treats all members as opaque. An independent format
codec handles a specific Japanese text table when explicitly selected.

Oversize/truncated/overlapping members and unsafe portable names fail closed.
Streams are bounded and the host supplies immutable sources, progress and
cancellation. Originals are never changed by this plugin. Published tests use
synthetic bytes. The original archive transport is MIT (LICENSE).

## CTD text codec in plugin 1.1.0

The experimental scanner looks for exactly four members named
`script_text_{ja,en,zc,zt}.ctd` in one HFA. Only the Japanese table is
editable. The codec requires LenZu 1.0 with the supported dense table,
an intact checksum, strict UTF-8 and CRLF records. Decoded text is limited
to 4 MiB. Only the tested subset with non-overlapping copies and codes
up to 13 bits is accepted.

Physical line numbers identify strings. Empty and whitespace-only records
stay in place. The writer preserves outer whitespace and checks control
tokens in order. Text inside a ruby pair can change. Unchanged documents
reuse the input bytes. Edited documents use literal blocks with a uniform
frequency table, recompute the checksum and zero the word at offset 0x2c.
The output can be larger than the original.

In the PC edition of *Witch on the Holy Night* tested here, the four
decoded table digests match the reference fixtures. A fresh read recovered
all 24,114 changed Japanese entries and 20 unchanged whitespace records.
The three other members stayed byte-identical. The table contains several
kinds of text and carries no speaker IDs. No MZP or CBG image support,
complete game profile, font verification or in-game test is implied.

The new `ctd.py` and `lenzu.py` are independently implemented under
GPL-3.0-only. No third-party code or game assets were included.

- [hunex-tools CTD](https://github.com/aaronbamblett/hunex-tools/blob/628a05028b71b273345073f698cc5d77d53bf54c/docs/formats/ctd-format.md),
  [LenZu](https://github.com/aaronbamblett/hunex-tools/blob/628a05028b71b273345073f698cc5d77d53bf54c/docs/formats/lenzu-format.md)
  and [reference digests](https://github.com/aaronbamblett/hunex-tools/blob/628a05028b71b273345073f698cc5d77d53bf54c/crates/hunex-ctd/tests/real_ctd.rs)
  at `628a05028b71b273345073f698cc5d77d53bf54c` (MIT).
- [MahoyoHDRepack](https://github.com/nike4613/MahoyoHDRepack/tree/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack)
  at `e8a8ae7ee443671ac937541917b5c8fd9de9ba98` (GPL-3.0).
  The PC repacker and LenZu managed reader and literal encoder informed
  the checks for the container layout, bit ordering and literal output.
