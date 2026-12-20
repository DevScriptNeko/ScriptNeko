# SPDX-License-Identifier: GPL-3.0-only
"""Verify native PAR crossword cell geometry and intersections."""

from scriptneko.sdk import GameAssetError

from .par_background_operands import OPERANDS


LAYOUT = tuple(tuple((f'par-background/{number:02}/{axis}',offset,heap,length,position)
                     for axis,(offset,heap,length,position) in zip(('row','column'),pair,strict=True))
               for number,pair in enumerate(OPERANDS,1))
ROUTES = tuple((key,'shared',offset,heap) for pair in LAYOUT for key,offset,heap,_,_ in pair)


def validate_crosswords(values):
    for pair in LAYOUT:
        glyphs = []
        for key,_,_,length,position in pair:
            text = values[key]
            if (type(text) is not str or len(text)!=length or not text.isalpha() or
                    any(ord(glyph)>0xFFFF for glyph in text)):
                raise GameAssetError('silver_case_crossword','Keep the original word length and use one BMP letter per cell')
            glyphs.append(text[position])
        if glyphs[0]!=glyphs[1]:
            raise GameAssetError('silver_case_crossword','Give both words the same letter at their native crossing')
