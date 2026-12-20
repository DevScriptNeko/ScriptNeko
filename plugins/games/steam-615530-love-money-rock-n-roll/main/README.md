# Love, Money, Rock’n’Roll — English story and native textures

For the exact Windows Steam installation identified by the recipe. Imports English story CSV cells and reads the corresponding Russian scenario to resolve explicit narrator IDs. The recipe also supports qualified raw, BC1, BC3, and BC7 textures. Compressed texture edits must be representable by their native block format.

The complete native no-op and combined dialogue and four texture edits passed fresh host import. External Addressables integrity, game runtime, UI strings, and other locale slots remain unverified.

References

- https://docs.lmr.su/books/komandy-scenariia
- https://docs.lmr.su/books/igrovye-resursy/page/scenarii-scenarios

The expanded English recipe also edits the 25 native UI XML files. English and default text spans are projected separately from native tags, non-English values and XML structure.

The named recipe reads the author’s 102 narrator display labels from the installed UI bundle. Labels shared by multiple IDs remain distinct in the project. Use the earlier UI recipe to translate the display-name table itself.

The resource graphics recipe adds 15 glyph atlas bitmaps and one emoji atlas. It preserves native glyph metadata and sidecar bytes; bitmap editing does not change glyph metrics or repertoire.

The combined profile selects English or Spanish from the installed native scenario on project creation. Spanish changes affect only explicit Spanish fields. It keeps the English defaults and shared fallback values unchanged.
