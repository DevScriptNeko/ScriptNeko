# No Sleep For Kaname Date — English text

Optional local profile for the exact English native files. Includes the original actor-linked dialogue, standard graphics bindings and 973 additional UI messages from qualified compiled calls. Conflicting speakers stay unresolved. The source group and all native inputs come from your own local installation.

The optional 1.14 profile also exposes the 14 English mental lock titles in the three Somnium scenes. Their source calls pair the Japanese title, localization key and guide. The 31 unused or indirect choice labels in the alternate E4 table remain untouched. Only the exact installed data is supported. Game display has not been tested.

Version 1.15 adds 4,179 English entries from 37 additional native tables. The localized key and original Japanese value occur together in the installed build. Masked character names, punctuation-only fields, unresolved entries and the alternate E4 choice tables are preserved. A native round trip does not verify on-screen use, text fit or font coverage.

Version 1.16 extends the manual profiles to Japanese and both Chinese editions. Each language includes the same 5,166 label keys. Source order is checked separately. Actor names follow the shared native metadata and scripts. Font coverage, visibility and alternate E4 choices remain unverified.

Version 1.17 offers a further 24 localized quantities for Japanese and both Chinese languages. Keep a single number and its original value. Unit suffixes can be translated or omitted. Font rendering remains unverified.

Version 1.18 offers four profiles that suppress concealed role names. All 94 affected lines remain editable. Three conflicting rows stay unassigned. Two authored-only conditional calls have separate codec metadata and no global speaker because in-game use is unverified. Older profiles retain their original semantics.

### Optional 1.19 cubemaps
Choose the manual **DDS cubemaps** variant in your source locale. Capture the original bundles first.
Run python tools/export_nosleep_cubes.py GAME OUTPUT from a matching source distribution to export the six-face DDS files.
Use a DDS-aware editor. Preserve the DX10 header, face order, native color space, block format and all mip levels.
Include only your edited files in the patch creator, retaining the exported scriptneko-hdr folder paths.
When creating a patch, ordinary images in a shared bundle can accompany an HDR or cube DDS edit. Unrelated ordinary images retain the 1.18 limits. The DDS files are
consumed as native changes. Keep an original backup. Unverified in-game face orientation and color response
require visual review on a licensed local installation. Never redistribute stock images.

### Optional 1.20 fixed-layout textures
The four manual 1.20 recipes keep the original object and resource positions for standard images.
The 1.19 prepared DDS workflow is unchanged. For built-in textures keep the full four-file catalogue group.
Use exact stock files. Editing pixels does not guarantee a correct appearance in the game.
Preserve existing projects on their recorded recipe version.

### Optional 1.21 timeline speakers

The four 1.21 recipes keep the 1.20 editing and installer rules. They add 325 source roles
from the subtitle timelines of this exact build. Thirty-two entries have a source actor
with the message window disabled. The links describe authored metadata, not on-screen
name visibility or proof that a particular scene plays. Unresolved roles remain blank.
The role table is derived from 23 scene bundles identified by their hashes in the recipe.
A text-only import uses the qualified table for that edition. It cannot verify separate
scene bundles from an unrelated installation.

### Optional 1.22 E4 labels (usage unconfirmed)

These four manual profiles keep the 1.21 dialogue and graphics scope. They also
let you edit 31 choice fields in E4_escape_outa, 14 in E4_escape_moma and 4 in
E4_escape_common. These are native string-map fields. No direct script reference
was found for any of the 49 additional labels. They have no speaker bindings and
editing them may have no visible effect in game. For verified choices only, keep
using a 1.21 profile. The automatic picker is unchanged.
