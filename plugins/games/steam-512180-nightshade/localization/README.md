# Nightshade — native dialogue and CRXG graphics

For the exact Windows Steam-associated installation identified by the recipe. Choose English or Japanese separately. The recipe uses the original speaker operand before each selected message. The protagonist token is displayed as Enju and unknown-name placeholders are left unassigned. The original operands stay in the script.

The codec preserves message controls and requires an exact CP932 representation. New glyphs and font replacement are outside this profile. The standalone choice and UI commands are preserved as opaque bytes. CRXG indexed edits must use the original palette.

All 237 local MES files passed direct no-op and the text-bearing files passed length-changing edits. The English recipe passed a complete native no-op and mixed dialogue/image export with fresh reads. Game runtime remains untested.

- [Official title and cast](https://store.steampowered.com/app/512180/Nightshade/)
- [Independent Circus MES format reference](https://github.com/cokkeijigen/MesTextTool)

## Story choices in 1.1.0

The optional newer recipes require Circus provider 1.4.0. They expose
118 English and 128 Japanese native story choices. The choice fields
carry no speaker. Both mixes re-opened all changed choice and speaker
fields and an edited CRXG image. The 972 source graphics were included
in each full import. Additional menu scripts and the text burned into
opening and ending videos are outside the qualified recipes.

## Shared menus in 1.2.0

The newer recipes add 17 menu and save prompts and 108 gallery or movie-menu
labels, preserving CP932, the native instruction layout and the old recipes.
All 125 changes were freshly parsed after SDK export of the 13 shared
files. Film pixels, glyph coverage and runtime behavior remain outside scope.
