# Exact Ren'Py7.4.1.1270 facts

The official tag objectbd66231b6845f8866033c80fada73b64854984dd points to
commitcea83dd5cbdde2ee64c993f34900d8fa0d386cd9. The saved local init, script,
loader and AST byte hashes match that commit exactly; no new original source
read was required for this comparison. See PRIMARY-SOURCES.json.

The author files are MIT-licensed. References describe format and loading facts;
none of their implementation is included in the provider:

- [Script framing/loading](https://github.com/renpy/renpy/blob/cea83dd5cbdde2ee64c993f34900d8fa0d386cd9/renpy/script.py):
  slot framing489–565; active-slot preference637–678; loose counterpart/cache
  selection680–768. Source matching is universal-newline UTF8 MD5. This digest
  is preserved; no protected key/lock is modified and nondefault locks refuse.
- [Runtime metadata](https://github.com/renpy/renpy/blob/cea83dd5cbdde2ee64c993f34900d8fa0d386cd9/renpy/__init__.py):
  script_version5003000, exact version tuple.
- [AST data roles](https://github.com/renpy/renpy/blob/cea83dd5cbdde2ee64c993f34900d8fa0d386cd9/renpy/ast.py):
  Say.what577+, menu caption/condition/block triples1534+, TranslateString.old/new
  separate fields2440+. Expressions and unknown/custom object uses stay opaque.

The independent adapter changes only exclusive proven Unicode instruction spans
in active slot2. Existing metadata, inactive compressed slot, native trailer and
unselected instructions are preserved. A paired-source package is necessary to
bind recipient source precedence; a parser success alone does not prove a useful
game patch. Explicit force-compile modes, modified loaders, fonts and runtime
rendering are outside this evidence. No game text, image, font or executable is
bundled; format references do not grant resource redistribution rights.
