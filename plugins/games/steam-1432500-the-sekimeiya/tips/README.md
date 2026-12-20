# The Sekimeiya: Spun Glass

Enable this optional exact-source profile and `vn_renpy_container` 1.39 or later.
The profile requires ScriptNeko SDK 2.25.1. It selects English story, tips, eight
interface scripts and 2,485 images from five SHA-256-pinned local archives.
Speaker labels are read locally from the installed archive’s compiled character
declarations. Archive rebuilds preserve those declarations in native form.

The profile uses an isolated, bounded worker for the large story script. Only
selected literals are editable. The inferred runtime is Ren’Py 7.4.4.1439.
See the [Ren’Py AST source](https://github.com/renpy/renpy/blob/7.4.4.1439/renpy/ast.py)
for the script-node structure. The player supplies all game data.

## Verification scope

Version 1.5.0 imported 23,095 fields across 10 documents and 2,485 images
with 2,977 decoded views. The narrative includes 22,911 source speaker
links. All five files exported byte-for-byte on a no-op run. One text
edit per document and one image edit passed fresh native readback in the
same export, with all source hashes unchanged.

This profile is partial. Dynamic text, video frames, the separate PDF,
font rendering, and runtime behavior remain outside the verified scope.

Optional 1.7 profile adds the authored note titles and summaries while retaining their line visibility and picture links. Questions remain outside this profile.

Optional 1.8 adds 24 English c5 question prompts and hints. Existing note and prepared-movie routes remain available. Choice captions and stored answer keys remain unchanged.

The optional Windows x64 recipe adds lossless JPEG-slot editing and requires the exact captured Ren'Py loader files. The loader files remain unchanged.
