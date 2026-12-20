# Fatal Twelve — English dialogue and graphics

This partial declarative profile targets the exact local Windows Steam edition of Fatal Twelve (app 620210). It requires ScriptNeko SDK 2.25.1 or newer and the separate Ren'Py provider with the exact codec versions named in `profiles.json`.

Select **English** as the project's source language and choose this profile. It edits the installed `english` Ren'Py branch. The Japanese and Chinese dialogue tables are preserved. If multiple profiles for this installation are enabled, select the one named **English dialogue and graphics** in the profile chooser.

- 18,179 scenario fields across 29 documents and 721 auxiliary fields across four documents.
- 7,360 scene fields have a local original character label. Labels use the authored base declaration, with the source alias appended where labels coincide. Edit the English runtime display strings through the separate character lexicon.
- 34 English-only blocks without a matching base identifier remain opaque under the exact installed Ren'Py selection logic.
- The inherited graphics rules select 3,134 existing images. The image RPA requires the four fingerprinted official Windows i686 loader files bundled with the local installation. Loader bytes pass through unchanged and are not part of a patch payload.

The stock host imported all 33 English text files and 3,134 images (3,140 editable views). The no-op export reproduced all seven fingerprinted inputs byte for byte. The mixed export applied an edit to each English text file and four image edits across the three archives. Fresh native readback verified all edited members and preserved 3,228 untouched archive members byte for byte. A separate text-only test verified 750 edits. Game runtime behaviour, dynamically generated text, font rendering and additional locale coverage remain unverified by this profile.

The package contains declarative metadata, this guide and the GPL-3.0-only licence. No game assets are included.


Choose optional English recipe 1.4 to edit the single JPEG as lossless artwork. The image keeps its path, dimensions and opacity. The compiled patch uses the exact local stock archive. Previously qualified prepared-film routes remain available. No stock artwork is included.


The optional English 1.5 recipe exposes the stock shared labels used by the gallery, plus the two configured game and window titles. Existing language names are preserved. Edited shared labels also appear in language slots that use the same stock fallback.
