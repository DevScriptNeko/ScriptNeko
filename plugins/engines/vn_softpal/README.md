# Softpal native codecs

The independent codecs qualify the stored, additive-footer PAC and plain Sv20 variant used by the exact profile for A Clockwork Ley-Line: The Borderline of Dusk.

- PAC preserves the original header and member names, order and unchanged payloads. It rebuilds member lengths, offsets and the modulo-2³² byte sum followed by `EOF `.
- Sv20 reads a fixed instruction-width table without execution. Only literal stack operands of the reviewed message and choice syscalls become editor units. Authored name operands provide speaker values. Dynamic calls and unknown operand types remain out of scope.
- The host view bundles `SCRIPT.SRC`, `TEXT.DAT` and `POINT.DAT` into a bounded virtual member. Export preserves `POINT.DAT`, appends new text records and changes only the selected message pointers. No-op export preserves every native byte. A modified record uses its original UTF-8 or CP932 encoding and preserves its control tokens.
- The raster codec handles native PNG payloads under `.PGD` labels. Native labels are restored exactly during archive export.

The plugin contains no game data. Format research used the installed build and these independent primary implementations as layout references. Their code and game resources are outside this package.

- [UnisonShiftManager PAC layout](https://github.com/marcussacana/UnisonShiftManager/blob/master/UnisonShiftManager/PAC.cs)
- [VNTranslationTools Softpal instruction documentation in source](https://github.com/arcusmaximus/VNTranslationTools/tree/main/VNTextPatch.Shared/Scripts/Softpal)

The expanded graphics codec keeps independent GE raw BGRA and closed mode-3 images in their native mode. PGD3 is an authored differential crop against a uniquely named GE image in its own archive. ScriptNeko displays the composited crop and regenerates the difference against the unchanged GE baseline. Shared GE bases stay outside the editable set. The exact TGA adapter preserves the uncompressed pixel layout and footer. Its grayscale variant requires opaque grayscale replacements.

GE mode 2 is registered separately and requires the `game-assets` NumPy dependency. It preserves the original shared 4:2:0 chroma samples and chooses native luminance values only when the RGB target is exactly representable. The writer keeps the original header and archive representation. Changes that require different chroma raise a representation error.

- [GARbro GE and PGD3 format implementation](https://github.com/morkt/GARbro/blob/master/ArcFormats/Softpal/ImagePGD.cs)
- [Truevision TGA 2.0 format specification](https://swarm.workshop.perforce.com/files/guest/perforce_software/utils/image-plugins/src/TGAPlugins/TGA_File_Format_Spec.html)
