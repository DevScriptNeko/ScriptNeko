# OneShot native English-slot support

This disabled provider reads the qualified Windows edition as inert data. It
never runs Ruby, game scripts, the game executable, or game DLLs.

## Scope

- 7,141 human-text entries from the native English-source PO catalog, event
  messages, choices, common events and database fields wrapped by the loader.
- 7,668 editable segments. Inline portrait changes split a message into separate
  units. Source evidence links 6,152 units to native portraits, including 5,195
  with verified names and 957 with exact native portrait identifiers.
- Protected native controls, variables, color operands, document/robot markers,
  portrait operations, transport whitespace and existing PO metadata.
- A single native package binds 279 read-only data files, 205 PNG portraits,
  both PO files, the font mapping and the exact executable/Ruby loader edition.

The matching game profile adds every other qualified PNG/BMP image. The layered
PSD is preserved: the native executable has no PSD image loader and uses the
matching PNG windowskin.

## Export and activation

Use **English** as the project source. Export writes translations to
`Languages/en.po`; select **English** in the game's language menu. This does not
create a new language menu entry. Other data files and loader binaries remain
byte-identical. Font selection remains the native English-slot mapping; verify
that its font contains the target language's glyphs before distribution.

The named speaker adapter changes only the metadata presented in the editor.
Original portrait operands remain in the exported text and resumable document.
Unknown names retain the physical portrait identifier, and units without a
confirmed portrait remain empty. The original identifier-only format remains
registered for existing projects.

## Safety

The PO reader accepts a bounded quoted-literal grammar without evaluation.
Output uses ASCII Ruby Unicode escapes, including braced non-BMP escapes, and
rejects interpolation. CRC collisions, changed controls, changed source fields,
forged snapshots, aliased streams and unsupported native data are rejected.

The package reconstructs each replacement from its original projection and
permitted target changes. Its bounded per-instance cache contains only immutable
projection bytes and primitive keys; every operation still rereads and hashes
all physical inputs. Batch callbacks preserve requested ordering and cannot
reenter the same batch.

See [Native format facts](NATIVE_FORMAT_FACTS.md) for primary references and
qualification limits. The older restricted adapters remain separately registered;
the current profile selects the complete native-context adapters.

## Other desktop languages

The optional `profile_oneshot_localized_slots` profile uses the additive
existing-localized-po format and native package. Its dedicated README describes
language selection and patch activation. Previous English format and package
identities remain registered.
