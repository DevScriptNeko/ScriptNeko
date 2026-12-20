# Fatal Twelve — Japanese base dialogue and graphics

Disabled GPL-3.0-only declarative profile for the exact local Steam Windows
edition, app **620210**. Version **1.3.0** requires SDK **2.25.0** and RenPy
provider **1.32.0**. It contains no executable entrypoint or original game data.

## Selected scope

- 31 RPYC documents, 18,287 editable fields and 7,359 native actor links.
  The Japanese base contains 18,213 fields, including some Latin system text.
  The additional 74 fields come from the main compiled interface screens.
- 3,134 images: 3,133 PNG files and one JPEG. Native dimensions remain fixed.
- Ordered opaque `%s` tokens and supported native controls remain protected.
  Unproved literals, dynamic text, other locale branches, fonts, audio/video
  and complete game-runtime support remain outside the profile.

Actor identifiers establish native dialogue associations; literal displayed
character names are not inferred where the source declaration is unqualified.
This profile is partial and does not claim every game feature is translated.

## Import and export

Enable the separate RenPy provider and this profile, then select the installed
game folder. Supply every fingerprinted file listed in `profiles.json`.
The `game/images.rpa` package also requires these exact vendor-loader files:

- `lib/windows-i686/SDL2_image.dll`
- `lib/windows-i686/Lib/pygame_sdl2/image.pyd`
- `lib/windows-i686/Lib/pygame_sdl2/version.pyo`
- `renpy/display/pgrender.py`

The five inputs form one inseparable native package. The image RPA cannot be
imported alone. Each loader hash must match the qualified official RenPy 7.3.5
Windows i686 build; other engine builds and platforms require qualification.
Loaders remain byte-identical passthrough outputs and receive no patch payload.

Edit the imported PNG views, then export to a new native output. PNG changes
are lossless. Arbitrary opaque JPEG artwork changes use lossless RGB PNG bytes
under the original `.jpg` archive name, accepted by this exact magic-sniffing
SDL_image loader. Alpha changes, nontrivial EXIF orientation and unsupported
metadata are refused. Unchanged native JPEG bytes remain exact; original
APP/COM metadata is preserved on promotion. Original installations stay read-only.

## Qualification and limits

The complete selected corpus passed SDK import, exact full-source no-op and
mixed native dialogue/image export with fresh readback. The actual 1920×1080
JPEG passed an arbitrary owned glyph/color edit with every RGBA pixel exact;
all other 2,868 image-archive members remained byte-identical.
All 74 newly selected screen fields passed import, editing, native export and
fresh readback. The other 294 members in the same archive retained their exact bytes.
Official vendor bytes, source and static imports qualify the loader route;
no game or original native binary was executed. This does not establish runtime
font coverage or permission to redistribute original or modified game assets.

Private receipts: `renpy-jpeg-promotion-native-host.json`,
`renpy-735-image-loader-vendor-facts.json` and the full-profile host receipt
under `.artifacts/game-profile-coverage-20261106/xp3-audit/`.
