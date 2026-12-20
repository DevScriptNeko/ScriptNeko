# Exact additional RPYC dialects and inert object-item records

This package extension uses independently written code and format facts. No
author implementation, game class, fixture, dialogue, font or image is included.
Engine source licensing does not grant rights over a game's content or establish
runtime/font acceptance. Original component MIT notices remain in LICENSE; the
combined graph/projection extension uses GPL-3.0-only, with COPYING.md terms.

## Primary source and runtime bindings

The author repository is https://github.com/renpy/renpy. The following exact
tags were dereferenced through GitHub's verified HTTPS API. Each referenced
`renpy/__init__.py`, `renpy/script.py`, `renpy/loader.py` and `renpy/ast.py`
contains Tom Rothamel's complete MIT permission header. References remain
private research inputs; no implementation is copied or adapted.

| Exact runtime | Author commit | Framing admitted by this explicit config |
| --- | --- | --- |
| 6.13.11.1715 | 5918606f3360ff517227ce6a7ec840d3b1fc10c4 | legacy zlib plus the original 16-byte source digest |
| 7.1.0.882 | 4b4c3b73a367fbb42d9aa2861f36b08433fc6864 | Windows RPC2, contiguous slots 1/2, active slot 2 |
| 7.1.1.929 | 41e9f86d1d3d5b1dd782c866765c98b74e100d7c | same explicitly bounded RPC2 form |
| 7.1.3.1092 | ec9e1c2aa5b38b79a1bba0d1fcdfab0284791039 | same explicitly bounded RPC2 form |
| 7.3.2.320 | 5664e29c7d22d5eb9aeeae45ee8ec16ed45b3f8a | same explicitly bounded RPC2 form |
| 7.3.5.606 | 40cefb1db6b8fb762fb8aea50bcbba99c8f565bf | same explicitly bounded RPC2 form |
| 7.5.3.22090809, Python 2 | 23e313d5e0376c9a1b13ae6beb7861368f8acc5b | same explicitly bounded RPC2 form |
| 8.3.0.24082114, Python 3 | 276e4b18083a3fd6e2bf3798766b4c5ce543645a | same explicitly bounded RPC2 form |

Each config is named `rpyc-<exact-runtime>-unlocked-literals-v1`, except that
7.5.3 inserts `-py2` and 8.3.0 inserts `-py3` after its runtime number. There is no general 7.x, 8.x or
unknown-runtime fallback. The shared 7.5.3/8.0.3 author tree selects its runtime
through PY2; a supplied Python 2 library and matching loader/source bytes must
bind the 7.5.3 profile. A missing version witness is not inferred from RPC2,
pickle protocol 2 or script-version metadata alone.

For the witnessed local versions, Sound of Drop, SHINRAI, Milk and Sona-Nyl
loader/script/init bytes match these exact author files. Analogue matches after
CRLF normalization only; original and normalized comparisons remain distinct.
This establishes static loader/format provenance, not game execution.

For the local 7.3.2.320 and 8.3.0.24082114 samples, the installed
`__init__.py`, `script.py`, `loader.py`, and `ast.py` each match the matching
author tag byte for byte. The projected role names remain `Say.what`,
`Menu.items`, and `TranslateString.new`; 8.3's additional Say metadata stays
opaque. This evidence does not establish complete dialogue or runtime support.

## Loading and literal roles

The author loader's archive branch chooses compiled RPYC. Archived RPY is not
exposed as an effective localization route. Loose RPY has a separate digest/
compiled-file precedence decision; editing or deleting its counterpart is not
part of this adapter. The native compiled metadata must retain version 5003000
and the ordinary `unlocked` marker. Every non-default lock remains refused.

6.13 uses a standard zlib protocol-2 metadata/statements pair plus the original
source digest. The later listed loaders prefer slot 2 over slot 1. This adapter
requires the narrow contiguous two-slot layout and validates ordinary zlib
checksums/EOF. Slot 1 and the source-digest provenance remain byte-exact. It
neither reruns static transforms nor compiles Python or reconstructs source.

The author AST assigns Say.what separately from who/expressions, Menu.items as
caption/condition/block triples, and TranslateString.new separately from its
immutable old anchor. Node state is the explicit slot dictionary tuple. Only
direct Unicode instruction spans used exclusively by these proven text roles
are editable. Constructor arguments, unknown statements, code, expressions,
custom classes and aliases into opaque uses remain unmodified. Speaker context
in added dialects requires a simple identifier no longer than 256 characters.

## Opaque object-item events

The protocol-2 grammar is also checked against the already documented CPython
2.7.18 primary opcode facts. APPEND/APPENDS and SETITEM/SETITEMS can target an
unresolved symbolic NEWOBJ/REDUCE record. In the added explicit dialects only,
the parser records their values in a separate bounded item-edge list. It does
not resolve a class, infer inheritance, call a constructor or apply a mutation.
The original two constructor children (global symbol and arguments) stay exact.

Any such event, including an empty one, makes its target and every reachable
constructor/state/item descendant opaque. A target cannot supply editable text
fields. Item edges have stable distinct incoming-reference labels, so a literal
or whole Say object shared with them is read-only. Cycles remain bounded inert
graphs. Primitive targets, wrong builtin container kinds, odd dictionary pairs,
unknown operations and malformed references still fail. Existing two dialects
retain strict refusal of symbolic item events and their original config/frame
identities.

The hard bounds are 64 MiB raw/expanded bytes, 1 MiB per
literal, 510000 nodes, 500000 memo IDs/stack, 2000000 edges, 4000000 operations, 1024
marks and 100000 projected units. Item edges count toward the same budget and
cancellation checks. Native bytes are the only serialization; changed output
patches selected literal instructions and reparses all projection facts.

Owned tests cover both old dialects, exact additional config names, unchanged
inactive slot/trailer and other instruction bytes, symbolic constructor/item/
state aliases and cycles, empty mutation taint, malformed shapes, edge bounds,
cancellation visits, forged snapshots and bounded speaker scans. Per-title
native corpus and host receipts are separate evidence; this file makes no
whole-game, complete-dialogue, font, runtime or redistribution claim.

The explicit `rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2` variant is bound to author commit `d337e47e1f173d1f5c8199c6a99f841b49605782` (MIT). Local Caffeine engine witnesses for `__init__.py`, `script.py`, `loader.py` and `ast.py` match that commit byte for byte. Only its exact Menu self-reference is treated structurally; unknown versions and independent opaque paths stay protected. Corpus and host qualification is separate from runtime or redistribution rights.

The `rpyc-6.99.14.3.3347-unlocked-literals-v1` config is bound to author commit `7bbe41d5a881e630357ee6dcfe0bd6605e2fbcb4` (MIT), whose loader and AST sources match the local engine witnesses. The node ceiling increased by 2% from 500000 to 510000 to admit one 500679-node corpus; every other resource limit and opaque-reference rule remains in force. Inputs above the node ceiling are still rejected. This does not establish runtime compatibility or complete game coverage.

The exact 7.4.5.1648, 7.4.11.2266 and 8.1.3.23091805 configs are independently bound to matching author engine sources, including loader and AST definitions. Their v2 selections admit only a Menu node's own `statement_start` self-edge, with the same opaque-path and placeholder protections.

The opt-in `rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4` further recognizes a Say self-edge and a Menu `statement_start` pointing to a known Say as structural links, following the documented AST field semantics. It never resolves symbols or changes that reference. Other fields, unknown nodes, non-self cycles and independent opaque references still taint descendants. In the local 137-file Fatal Twelve corpus this changed exactly seven literal classifications; seven synthetic alias, unknown-field and control tests pass on Windows and Linux. Neither that corpus nor this grammar proves game runtime, font or redistribution rights.
