# AliceSoft System 4 codecs

These independent GPL-3.0-only implementations handle the explicit formats
observed in local resources. The engine plugin runs no game or game script.

- **AFA2** accepts a bounded zlib INFO table, no file-number column, strict
  CP932 names, DUMM zero padding, and a DATA block that exactly spans the
  original end. The writer preserves the data start, directory order, names,
  unknown fields, and the entire original DATA payload. It appends changed
  payloads and updates only the appropriate offsets, sizes, and framing.
- **AIN6** accepts the ordinary AI2/zlib wrapper and the exact MSG1 structure
  between two profile-pinned hashes. The byte representation inside each MSG1
  entry is additive by position, independent of any external secret or
  licensing input. It is not a general resource decryption path. Translation
  keeps unselected messages and every non-message byte intact. The finite
  AIN6 opcode-width table is used for structural reading only. Unambiguous
  adjacent literal calls provide display or portrait speaker labels. Control
  targets entering the middle of a call sequence and conflicting uses of a
  message ID leave that message without a speaker.
- **WebP** accepts either ordinary lossless VP8L or the bounded System 4
  advisory RIFF framing with OVER and optional NULL chunks. The public
  raster codec decodes a structurally normalized in-memory copy and verifies
  exact changed pixels. Export restores the native advisory size relationship
  and preserves the private chunk bytes. No-op export is byte-identical.

- **FLAT/QNT2** selects only the plain type-2 image records in the
  qualified LIBL section. The encoded library names, other record types,
  FLAT timelines and metadata are copied as opaque bytes. QNT2 image edits
  preserve dimensions, RGB/alpha representation, edge-padding samples
  and the native header. The writer updates only affected lengths and payloads.

Format facts reviewed from [libsys4 AFA2](https://github.com/nunuhara/libsys4/blob/b14839f23af0963abbdb17f7cac57a36fd8e9bd2/src/afa.c),
[AIN](https://github.com/nunuhara/libsys4/blob/b14839f23af0963abbdb17f7cac57a36fd8e9bd2/src/ain.c),
[FLAT](https://github.com/nunuhara/libsys4/blob/b14839f23af0963abbdb17f7cac57a36fd8e9bd2/src/flat.c),
[QNT](https://github.com/nunuhara/libsys4/blob/b14839f23af0963abbdb17f7cac57a36fd8e9bd2/src/qnt.c)
and [instruction declarations](https://github.com/nunuhara/libsys4/blob/b14839f23af0963abbdb17f7cac57a36fd8e9bd2/src/instructions.c),
revision `b14839f23af0963abbdb17f7cac57a36fd8e9bd2`. These source files declare
GPL-2.0-or-later. No implementation, binary, or asset was copied from the
upstream project. Numeric framing, adjacency and byte arithmetic are checked
against local specimens and independently created fixtures. The System 4
private WebP chunk extent was confirmed from local structural metadata only.

No protected container route is provided. This assessment applies only to the
reviewed ordinary archive/compression framing and self-contained message
representation. Technical compatibility does not establish legal permission
to redistribute game data or modified assets.
