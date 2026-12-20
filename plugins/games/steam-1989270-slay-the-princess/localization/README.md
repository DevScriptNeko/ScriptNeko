# Slay the Princess English archive profile

Enable the existing RenPy container and Slay the Princess LA8 atlas providers before importing. The profile selects one exact Steam Windows English source archive. Includes compiled literal dialogue with authored speaker labels, PNG, JPEG and the native LA8 atlas. WebM, GIF, font editing and callable UI expansion are outside this profile.

The optional Enter Cabin preset accepts one prepared visible VP8 keyframe in a 1920x1080 IVF, 30000/1001 fps, at scriptneko-slay-cabin/final-picture.ivf in the patch extra-file upload. The stock English archive is required. The IVF is consumed by the patch builder. Only the final Cabin picture is editable. The ordinary English static preset remains the automatic selection.

The four-opaque-pictures preset accepts prepared one-picture VP8 IVF files under scriptneko-slay-opaque/ with slot names enter-cabin, ending-reality, pristine-reality or menu. Select 1920x1080 at 30000/1001 for enter-cabin and menu, 24000/1001 for ending-reality, and 40/1 for pristine-reality. Upload any subset using distinct paths. The exact stock archive is required and all other native pictures, clock and audio data remain exact.

The optional direct UI preset adds 485 visible English captions from the exact native screen script. It preserves lookup keys, styling and non-caption expressions.

The Polish preset edits the existing built-in Polish tables and story. The English lookup keys stay intact.

The optional gallery-hints preset adds 300 existing Polish translations appearing in gallery previews and locked-item hints. The exact lookup keys remain intact.

The gallery fallback preset presents four original-text hints with empty translation fields. A translation is added to the archive only when a field contains a new target.

## Optional local TrueType fonts

Enable **Loose raster resources** alongside the RenPy container and Slay atlas providers. Select **Polish gallery and prepared TrueType fonts** explicitly in the project wizard. Import the original `game/archive.rpa`, `game/gui/fonts/EastSeaDokdo-Regular.ttf`, and `game/gui/fonts/KelmscottRomanNF.ttf` from the matching Steam installation. This preset includes the four optional gallery translations.

In the patch generator, open **Additional files** and choose the folder `scriptneko-slay-fonts`. Put either or both authorized replacement fonts in that folder as `east-sea.ttf` for East Sea Dokdo or `kelmscott.ttf` for Kelmscott Roman. An omitted replacement keeps the original font. The installer requires the matching originals and saves a backup before replacing them.

Each replacement must be a standalone TrueType outline font from 64 KiB to 16 MiB with a Unicode character map for printable ASCII and all 18 uppercase and lowercase Polish letters. For `kelmscott.ttf`, the size in bytes modulo 65,536 must be at most 22,220 to fit the stock-relative patch. Include the replacement's license or attribution when required. For a shared patch, choose fonts you have permission to redistribute.
