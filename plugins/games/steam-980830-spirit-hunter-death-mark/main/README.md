# Spirit Hunter: Death Mark

Enable the Death Mark EXGr graphics provider and the exact Steam Windows
profile. This profile includes 64 indexed textures. Each opaque grayscale
pixel in the editor represents the existing palette index from 0 to 255.
The bitmap palette, row padding, animation data, native image dimensions,
and all unrelated bytes in each member are preserved. Edited ZIP sources
retain their ordinary Deflate transport and updated archive checksums.

The larger true-color and animation scope requires separate qualification.
This installation's scenario files and speaker assignments remain outside
this graphics profile.

Version 1.1 adds 728 true-color BGRA planes. Large images use separate PNG
tiles positioned on the original canvas. An export preserves the original
native descriptors and opaque animation suffixes. Version 1.0 remains
available to workspaces pinned to the earlier indexed-only recipe.

Version 1.2 also exposes exact EXGr planes inside paired YPAC animation
archives and twenty DDS UI sheets. Headers, SpriteStudio XML and other
original animation data remain intact. DXT5 edits must be representable
by the existing compression block palette.
The same recipe includes sixty standalone EXGr containers with 65 artwork
planes and the 76-image native portrait group.

## Optional EN/JA glyph masks

Version 1.3 adds a separate manual profile for four exact Steam Windows
font files under the game's `resource/` directory. It exposes three
existing glyphs per font. Keep the PNG dimensions and white RGB channels
unchanged and edit only alpha. The exported patch requires the exact
original fonts and preserves their character maps, metrics and other
glyphs.

The graphics profile 1.2 remains the automatically detected option.
The original fonts have no independent rasters for the 18 Polish
diacritics. Adding or reassigning characters is outside this profile.


### Optional Polish EXF1 fonts

Choose the manual 1.4.0 font recipe, English source and Polish target. Upload the four exact original EXF1 resources. The 12 existing mask previews remain available. In Create patch, add a folder named `scriptneko-death-mark-fonts` with the exact [Noto Sans file](https://raw.githubusercontent.com/google/fonts/5026800714d07231937d92eb4cceabf06e05d74e/ofl/notosans/NotoSans%5Bwdth%2Cwght%5D.ttf) as `noto-sans.ttf` and its matching [SIL OFL 1.1 notice](https://raw.githubusercontent.com/google/fonts/5026800714d07231937d92eb4cceabf06e05d74e/ofl/notosans/OFL.txt) as `ofl.txt`. The patch uses these local inputs to generate 18 glyph masks for each original font and includes the license notice. This recipe edits only the four font resources. The installer requires all original font bytes.


## Optional indexed EXGr RGB palettes

Edit 66 indexed BMP color tables from the exact Windows Steam EXGr resources. Each 16 by 16 grid represents the 256 native RGB entries, from left to right and top to bottom. Keep the grid fully opaque. Export preserves the fourth palette channel, the original pixel indices, and the animation data.

The full graphics profile 1.2 remains the default for the detected installation. Choose preset 1.5 manually for palette editing.
