# A Space for the Unbound: native English text, UI and graphics

Disabled by default. The hash-qualified Windows recipe uses Unity 2020.3.31f1
and selects 16,422 editable literal fragments: 14,134 from 11,323 English I2
fields and 2,288 from native initial uGUI/TMP labels. Source SAY descriptions
provide explicit character labels for 12,254 fragments. Controls, variables,
layout, other language slots, actor names and unknown data remain unchanged.

The recipe includes all 13,534 positive RGB24/RGBA32/Alpha8 textures, exposing
13,613 mip/frame views. It owns 300 physical files across 200 source groups.
The two files shared by I2, initial UI and images have a single owner; UI is
applied after image/I2 rebuilds. One hundred additional level files expose UI
through the single-file archive contract. No SDK package rule is relaxed.

All dialogue and image targets were edited, exported and checked after fresh
normal SDK import. A separate whole-UI SDK test covers all UI and I2 targets,
all source actors, both shared raster owners and 104 byte-identical no-op
outputs. A combined native test retained every prior image/I2 edit while
changing all UI components in the two shared sources. Whole UI-containing
SerializedFiles also preserve all unselected objects. Original files stayed
unchanged, and current provider hashes are bound to these complementary proofs.

Alpha8 images are exposed as opaque grayscale masks and must remain grayscale.
Their appearance in game depends on shaders and has not been verified.
Modified streamed data is appended while preserving the original resource
prefix. Select **English** in game: this recipe replaces that slot and does not
add a language-menu entry or target font. Gameplay, shader appearance, target
glyph coverage and typography were not verified by executing the game. Store
and depot provenance are not certified. No game assets, fonts, keys, game code
or third-party implementation are distributed by this profile.

Native format facts: [UNBOUND_NATIVE_FACTS.md](../../../engines/vn_unity_container/UNBOUND_NATIVE_FACTS.md).
