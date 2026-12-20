# Zero Escape CFSI provider

Local codec for the clear Zero Time Dilemma CFSI container, its native DDS and PNG graphics, and subtitle tables with source actors. The subtitle projection joins native event RTZ speaker references to asset actor names. The codec preserves unknown resources and archive metadata when rebuilding supported text or images. Image edits retain native dimensions and the original DDS channel and compression model. Compressed color blocks must represent the requested colors exactly.

The provider was implemented independently and contains no original game resources. It targets the explicit Windows source layout pinned by the companion profile. Its offline rebuild was verified without running the game.
