# AI: THE SOMNIUM FILES - nirvanA Initiative

Disabled, data-only recipes for the exact local Windows installation associated
with Steam app 1449200. Enable `vn_nosleep_msgpack` 0.6.0 and
`vn_unity_container` 1.13.0. Requires SDK 2.25.0. Other builds require separate
source-fingerprint and native-layout qualification.

## Native text and character links

| Source locale | Editable units | Native actor links | Documents |
| --- | ---: | ---: | ---: |
| English | 31,644 | 28,965 | 379 |
| Japanese | 31,229 | 28,998 | 381 |
| Simplified Chinese | 31,032 | 28,965 | 378 |
| Traditional Chinese | 31,040 | 28,998 | 378 |

Text comes from native MessagePack or bounded lazy string dictionaries.
Character links use the original PsyncA v35 script operands and native name
maps, not guessed identities. The 412 script inputs remain unchanged.
Keys, native dictionary hash chains, ordering and message-control spans remain
protected. Nullable, malformed and non-dialogue/test maps outside the qualified
contract remain opaque. Unresolved character assignments remain empty.

## Native image scope

The complete standard 8-bit Texture2D inventory contains 6,324 images:
5,377 in asset bundles and 947 in loose SerializedFiles/resource groups.
This includes the separately bounded large bundles, native streaming-mip flags,
inline storage and same-bundle CAB resource aliases.

Edits retain dimensions, native mip levels, resource prefixes and unrelated
objects. Large mip levels use spatial PNG tile views. Unchanged exports retain
original native bytes. BC1/BC3 edits require representable native block palettes;
BC7 also has exact representability limits. An arbitrary translated PNG can be
rejected; this recipe does not promise unrestricted block-compressed artwork.
Alpha-only images retain their native alpha semantics.

The 210 HDR/half-float textures and 37 empty placeholders remain outside the
editable 8-bit image contract. Audio, video and fonts remain opaque.

## Verification and remaining limits

The full English workspace imported all 6,324 images and 379 text documents.
Its unchanged export matched all 1,343 physical inputs. A mixed text/image
export passed fresh native reads. Additional native mixed tests cover 92 image
edits across changed source/codec families, including the large and loose
resource groups. Every qualified text unit in all four locale recipes passed a growing edit
and fresh native read, preserving original script inputs and source hashes.
The per-instance projection cache rereads and hashes all physical inputs on
every call and retains only bounded immutable primitive facts.

The inspected Addressables JSON catalogue assigns CRC zero and ordinary local
loading to the 5,377 selected bundle textures. No catalogue integrity check is
disabled or edited. This is native-data verification, not game execution:
font coverage, gameplay, shader behavior and a complete playable translation
have not been tested.

This profile contains metadata only. No original game assets, dialogue,
executables or keys are distributed. Independent profile code is GPL-3.0-only;
provider dependencies retain their own notices.
