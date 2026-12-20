# Ren'Py English translation blocks and original GIF rectangles

Enable vn_renpy_container before vn_renpy_fresh. Athanasy accepts only the English source layout and its observed character identifiers. The source reader preserves comments, previous source strings, language headers, interpolation, {} and date directives. The two matching compiled achievement tables use the existing RPYC reader. The catalog does not map labels to invented identities.

Misericorde keeps original GIF palettes, local image rectangles, timing, disposal, offsets, loop extensions and all untouched image streams. Edits must use colors in the corresponding original palette. Transparency is binary. The wide panorama is split into contiguous horizontal views. The adapter exposes stored rectangles instead of synthesized playback frames.

References include [Ren'Py](https://github.com/renpy/renpy/blob/master/renpy/script.py) under the [Ren'Py license](https://www.renpy.org/doc/html/license.html), [Pillow GIF](https://github.com/python-pillow/Pillow/blob/main/src/PIL/GifImagePlugin.py) under [MIT-CMU](https://github.com/python-pillow/Pillow/blob/main/LICENSE) and the [GIF89a specification](https://www.w3.org/Graphics/GIF/spec-gif89a.txt). Uses the existing ScriptNeko source reader. No third-party implementation or assets were copied.
