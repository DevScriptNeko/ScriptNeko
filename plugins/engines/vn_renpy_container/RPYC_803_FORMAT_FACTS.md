# Ren'Py 8.0.3 compiled literal candidate

The independent, inert symbolic-data parser additionally exposes the explicit
`rpyc-8.0.3.22090809-py3-unlocked-literals-v1` selection. This adds only an
explicit version branch: its limits, framing, locked-input refusal, symbolic
graph and conservative editable-literal projection remain unchanged. There is
no generic 8.x fallback, execution, Python deserialization, decompilation,
key search, lock transformation, compiler or bundled game code.

The Ren'Py author's exact MIT-licensed source at commit
[`23e313d5e0376c9a1b13ae6beb7861368f8acc5b`](https://github.com/renpy/renpy/tree/23e313d5e0376c9a1b13ae6beb7861368f8acc5b)
contains the [loader and RPYC framing](https://github.com/renpy/renpy/blob/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy/script.py)
and [statement field roles](https://github.com/renpy/renpy/blob/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy/ast.py).
These were used as format facts only. The existing independent parser retains
its original MIT notice and GPL-3.0-only contributions; no external source or
game content is included by this variant.

For the measured local Scarlet Hollow edition, the runtime source files
`__init__.py`, `script.py`, `loader.py`, `ast.py`, and `compat/pickle.py` match
the corresponding author files byte-for-byte. This is a static observation,
not proof of the code loaded by a running game. A full source fingerprint is
still required for each supplied edition. Font support, displayed results,
all dialogue, executable behavior and rights to distribute game content are
outside this contract.
