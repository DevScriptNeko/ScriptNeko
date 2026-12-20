# Exoscript English source and cache pairs

This disabled plugin implements a local parser for an edition of *I Was a Teenage Exocolonist*. It reads game data as inert bytes. It does not evaluate stories, predicates, calls, the game's libraries or a game compiler.

## Editing contract

- Each physical EXO story and matching EXOC cache form one package. The editor displays the English story clauses once. One edit changes the original source field, the corresponding length-prefixed UTF-8 cache field and any matching repeated snippet in that cache.
- The parser retains comments, byte-order marks, line endings, native commands, branch data, nested conditions and non-text fields. Its read-only tree walk checks extents, array counts, depth and primitive tags. Mismatched source and cache files fail validation.
- `alignment.py` records only per-field counts of authoring clauses and indexes of repeated snippets. Every aligned source value must match the corresponding cache field. A hidden continuation or a compiler-generated button without a raw text field remains outside editing.
- An explicit compiled speaker command applies to its own result. The counts and identifiers must agree with the source commands. No name is inferred from story filenames, surrounding quotes or artwork. A conditional assignment, reset, competing declaration or subsequent character-image change gives no direct link.
- The TSV adapter edits named display columns only, leaving row identifiers, empty cells, notes, formulas and unrelated columns in their existing positions. The English table source and cache files are validated again after edits. When rebuilding a pair, the adapter accepts a replacement only if it can recreate it exactly by applying its editable changes to the supplied original.

## Format references

Sarah Northway publishes [Exoscript](https://github.com/sarahnorthway/Exoscript) under [The Unlicense](https://github.com/sarahnorthway/Exoscript/blob/main/LICENSE). Its template declarations describe how choices, predicates, assignments and calls are serialized. The independent Python implementation uses the format facts and observed record boundaries. No game story, authoring code, executable, proprietary assembly or artwork is included. The reference project's license does not license assets from the game.

The [developer's mod guide](https://steamcommunity.com/sharedfiles/filedetails/?id=3727950488) describes raw stories, compiled caches, data tables and local text mods. A separate local mod can use raw EXO stories without EXOC. The paired profile also writes compiled counterparts for use with this exact data layout. No game was started to validate rendering, runtime cache selection or Workshop loading.
