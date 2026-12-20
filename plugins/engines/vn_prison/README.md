# Paired English statements and indexed BMPs for Ren’Py

Use the Steam Prison English profile with the bundled `vn_renpy_container` engine. The English scenario uses two custom statement forms. The codec requires the same text in a source-style statement and its parsed literal or list of options. A write updates both copies. Labels, keys, control markers, the inactive RPC2 slot and the source digest are preserved. Reopening the output must recover the expected text and roles.

The reader uses ScriptNeko’s bounded symbolic protocol reader. It never unpickles input, runs a script, imports a game module, resolves a class or evaluates expressions. Non-default lock markers and unqualified statement shapes are rejected. The bitmap adapter handles only the observed uncompressed 1280 × 720 indexed layout with a counted two-byte terminator. It uses the SDK raster implementation and restores the original header, palette and terminator.

## Sources and scope

The field layout was independently checked against local data. The [upstream AST reference](https://github.com/renpy/renpy/blob/7.5.3.22090809/renpy/ast.py) describes translation blocks and user statements. The [engine license documentation](https://www.renpy.org/doc/html/license.html) distinguishes the engine and its components from game material. No upstream implementation, dialogue, credentials or assets are copied into this plugin.

The code is GPL-3.0-only. Review your rights before distributing translations or modified archives. No permission to redistribute game content is implied.
