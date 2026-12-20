# Christmas Tina: native story and raster images

Steam app **1049100**, local Windows edition, exact source SHA-256 pins.
Enable the `vn_unity_container` engine **1.20.0 or newer** before selecting this
profile. ScriptNeko SDK **2.25.0 or newer** is required.

- **9,246 English scenario entries** in 33 nonempty native AdvImportBook objects.
- **374 contextual values** in the native English resource folder, including
  multiline sound descriptions and 100 qualified notebook values. Four
  malformed notebook records remain byte-identical and cannot be edited.
- **3,775 direct native voice-group labels**; `mob` remains a generic group.
- **2,763 positive-size native Texture2Ds**, covering all root and bundle images
  found by the complete native metadata census.
- Nine source groups own 15 physical files. Files are rebuilt locally.

Literal `\n` packets retain their count. Native cell sizes and UTF-16 grid totals
are updated. Voice paths, command cells, opaque objects and unrelated metadata
remain unchanged. Arbitrary edited BC1/BC3 colors and alpha are stored losslessly
as native RGBA32, preserving every other mip's decoded pixels. Empty/equal edits
retain the original compressed image. The separate standard native-format engine
route remains available for edits restricted to original BC palettes.

Qualification covers full import, byte-identical no-op of all 15 files, changes to
every story entry and all 374 qualified UI values, fresh native reimport, and 27 arbitrary-color/alpha image edits
across every source/native format. Complete decode and byte-identical image no-op cover all 2,763
images. Games were not launched and originals remained unchanged.

English resource selection follows native ResourceManager paths; several native
object names still end in `SC`. Their object names are not used to guess locale.

Seven zero-size Texture2Ds are placeholders. Four malformed notebook records,
movies, audio, font rendering, line layout and gameplay are separate scopes. This is
native source qualification, not a complete-game runtime certification.

Native StreamingInfo offsets are uint32: each resource stays below 4 GiB and
oversized exports are rejected. RGBA payloads are larger than BC payloads;
simultaneous promotion of every main-bundle image would exceed this bound.

See the engine's `TINA_NATIVE_FACTS.md` for native schema and loader facts.
No game assets or closed implementation are distributed with this profile.
