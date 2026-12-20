# LUNARiA -Virtualized Moonchild-

This profile pins the English Windows sources from [Steam app 2983260](https://store.steampowered.com/app/2983260/). Its [VNDB release](https://vndb.org/r102261) links to v29444. Enable the profile and the optional LUCA engine provider.

The profile reads 7,271 English text units in 47 script documents and supplies 3,905 source speaker links. The source roster's Japanese label is used when an English name is absent. Text can change length. Export preserves source controls and relocates local jumps, inter-file calls and chapter bookmarks.

The graphics profile covers 2,949 native CZ textures with 2,958 PNG views. Large backgrounds are split into lossless tiles when needed. Image exports preserve geometry, crop data, original resource links and native checksum tables. Indexed images require colors representable by the original palette mode.

Version 1.2 adds 87 indexed font atlases from eight archives. Atlas edits preserve each native header, palette and geometry. The two separate font metrics archives retain their original bytes. The successor also supports editing the body of English dialogue with native speaker tags while retaining the prefix and reset. Existing projects can still use the previous recipe.

ScriptNeko import, native export and reimport were verified on the local Windows edition. The English recipe was tested through the project import workflow, including a mixed export of dialogue, a regular image and a font atlas. Movies, audio and runtime are outside the verified scope.

The same Steam build has optional `profile_lunaria_ja` and `profile_lunaria_zh_hans` recipes. Each includes 7,271 native fields, 3,905 source voice links and 29 additional source speaker labels. Enable only the desired LUNARiA profile plugin when using installed-game detection. The three recipes match the same native files.

Version 1.3.0 adds 29 unvoiced speaker labels taken from native English authored message tags; the existing 3,905 voice links keep their roster labels. The original markup and text slots remain intact. Projects created with the two earlier recipes retain their original behavior. Requires LUCA provider 1.13.0.
