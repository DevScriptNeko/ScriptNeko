# Birth ME Code

This exact Windows Steam-associated profile reads English VNgen dialogue and
character names from GameMaker bytecode operands. It also imports 70 native
RGBA atlas pages. Enable the GameMaker codec plugin and provide the matching
local `data.win`.

Each edited dialogue must fit its original UTF-8 byte window. Keep VNgen
inline commands. Every atlas must keep its dimensions and fit its original
PNG prefix. Shared or dynamic text that could not be assigned to a qualified
dialogue operand, fonts, puzzle menus and runtime are outside the verified
scope. The profile contains no game assets.


Version 1.1 requires GameMaker provider 1.4. The Safekeeping scene adds
94 fixed-window dialogue fields, including 91 linked to native literal
speakers. The existing 8,519 unit identities and 70 atlases remain in
the new recipe. Older workspaces keep the preserved 1.0 recipe.

The source analysis used the matching local bytecode and the
[public GameMaker instruction tooling](https://github.com/UnderminersTeam/UndertaleModTool/blob/bf485707c9c917fc3f153e78a82ef6f707c5821c/UndertaleModLib/Models/UndertaleCode.cs)
as a format reference. The projection was implemented independently
and is limited to direct fixed-window writes. No game assets are included.


Version 1.2 requires GameMaker provider 1.5. It also imports 12 directly
drawn UI strings from the startup, settings, keyboard and endings screens.
Known code and function-chain fingerprints protect the verified string
positions. The [GameMaker draw_text contract](https://manual.gamemaker.io/monthly/en/GameMaker_Language/GML_Reference/Drawing/Text/draw_text.htm)
identifies the visible text argument. The older recipes and their source
fingerprints stay available. No game resources are shipped.


Version 1.3 adds seven typed settings labels and a flowchart warning.
Their fixed string slots are also protected by the exact native code and function chain.
