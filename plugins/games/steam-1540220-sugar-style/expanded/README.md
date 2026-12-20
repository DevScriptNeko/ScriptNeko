# Sugar*Style for Windows, Steam 1540220

Enable profile_sugar_expanded, vn_bgi, vn_sugar_text and vn_sugar_cbg for a new project. Use English source text and the matching 26 unmodified archives. Existing projects keep their previous recipe.

The main script covers all 42,876 nonempty message instructions. The editor splits prose around inline formatting. The 44,034 editable fields include choices, map and save labels. 30,383 fields have source speaker annotations from 29,622 message instructions. Leave native control tags unchanged and use CP932 characters. A dynamic system message without a literal and unknown auxiliary instructions are outside this scope.

The 8,571 CBG1 and 397 CBG2 entries are separate native assets. Preserve dimensions and do not add alpha to a 24-bit image. CBG2 uses the original quantizers and verifies changed colour blocks against the host decoder. The encoder rejects excessive error, unrepresentable colour values and edits that alter coded padding. Alpha uses lossless native encoding. The 24-bit projection for colour processing is internal. Export retains CBG2 and the original bit depth. No changes are made to the game executable.

The format implementation uses the existing ScriptNeko BGI codecs. See plugins/engines/vn_bgi/CBG_FORMAT_FACTS.md for sources and licensing. Runtime display, fonts, line wrapping and installer behavior have not been tested.
