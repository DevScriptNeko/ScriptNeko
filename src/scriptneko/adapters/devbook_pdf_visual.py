# SPDX-License-Identifier: GPL-3.0-only
"""Append inert visual layers to one exact stock development book.

The 47 frozen entries contain offsets and object numbers, not PDF resources.
The writer accepts no foreign PDF. It implements only the incremental-update
structures in PDF 1.5 and captures each replaced page from the local stock file.
"""

from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
import re
import zlib


STOCK_SIZE = 14_151_786
STOCK_SHA = '6f71892deb90122e0df0e45eb73fd1b814e26324c663f168fc7bbfeb48f9afb1'
POINTS = (612, 792)
PIXELS = (1224, 1584)
LAYER = b'/ScriptNekoDevbookVisual'
MAX_APPENDIX = 16 * 1024**2
STOCK_CATALOG = 8586
FIRST_NEW_OBJECT = 8606
STOCK_XREF = 216
# (page object, extent start, extent size, contents ref start/end, XObject insertion).
PAGE_LAYOUT = (
    (8588, 1919, 370, 24, 32, 245),
    (1, 538571, 490, 21, 26, 233),
    (27, 775276, 2271, 22, 28, 273),
    (243, 1226292, 1932, 23, 30, 256),
    (417, 1465956, 996, 23, 30, 291),
    (483, 1648674, 875, 23, 30, 243),
    (545, 1877738, 585, 23, 30, 243),
    (579, 2124087, 1758, 23, 30, 243),
    (735, 2393195, 1514, 23, 30, 268),
    (869, 2674751, 585, 23, 30, 243),
    (903, 2875419, 418, 23, 30, 291),
    (911, 3063179, 1260, 23, 30, 291),
    (1005, 3328735, 2127, 24, 32, 293),
    (1179, 3608227, 953, 24, 32, 278),
    (1237, 3862684, 917, 24, 32, 245),
    (1295, 4100063, 793, 24, 32, 278),
    (1337, 4442275, 840, 24, 32, 245),
    (1391, 4737705, 860, 24, 32, 245),
    (1443, 5167851, 380, 24, 32, 245),
    (1451, 5392316, 1800, 24, 32, 245),
    (1599, 5662769, 1411, 24, 32, 258),
    (1709, 5928036, 2406, 24, 32, 293),
    (1901, 6217136, 2866, 24, 32, 271),
    (2135, 6509491, 2146, 24, 32, 271),
    (2310, 6807490, 368, 24, 32, 293),
    (2313, 7214066, 1980, 24, 32, 245),
    (2475, 7484087, 1268, 24, 32, 293),
    (2563, 7758351, 507, 24, 32, 232),
    (2587, 7978211, 1848, 24, 32, 293),
    (2729, 8254456, 1560, 24, 32, 245),
    (2842, 8511917, 380, 24, 32, 245),
    (2850, 8804488, 1048, 24, 32, 293),
    (2921, 9433595, 586, 24, 32, 293),
    (2944, 9595074, 1788, 24, 32, 293),
    (3087, 9863210, 1393, 24, 32, 278),
    (3193, 10063293, 1900, 24, 32, 245),
    (3349, 10328101, 1628, 24, 32, 293),
    (3477, 10640900, 1420, 24, 32, 245),
    (3588, 10880896, 1748, 24, 32, 293),
    (3720, 11184853, 1648, 24, 32, 293),
    (3849, 11477037, 1820, 24, 32, 245),
    (4003, 11759941, 808, 24, 32, 293),
    (4048, 11880121, 1388, 24, 32, 293),
    (4153, 12083831, 546, 24, 32, 293),
    (4172, 12337472, 1128, 24, 32, 293),
    (4246, 12616347, 1648, 24, 32, 293),
    (4370, 12898019, 1148, 24, 32, 293),
)
PAGES = len(PAGE_LAYOUT)
TRAILER = re.compile(rb'/ID\s*\[\s*(<[0-9a-f]{32}>)\s*(<[0-9a-f]{32}>)\s*\]\s*>>'
                     rb'\s*startxref\s+(\d+)\s+%%EOF\s*$')


@dataclass(frozen=True)
class VisualChange:
    bounds: tuple
    colors: object
    alpha: object


def require(condition, message):
    if not condition:
        raise ValueError(message)


def object_bytes(number, body):
    return f'{number} 0 obj\n'.encode('ascii') + body + b'\nendobj'


def stream(fields, data):
    return (b'<< /Length ' + str(len(data)).encode('ascii') + b' ' + fields +
            b' >>\nstream\n' + data + b'\nendstream')


def image_body(image, mask=None):
    width, height = image.size
    color = '/DeviceGray' if mask is None else '/DeviceRGB'
    dictionary = (f'/Type /XObject /Subtype /Image /Width {width} /Height {height} '
                  f'/ColorSpace {color} /BitsPerComponent 8 /Filter /FlateDecode /Interpolate false')
    if mask is not None:
        dictionary += f' /SMask {mask} 0 R'
    return stream(dictionary.encode('ascii'), zlib.compress(image.tobytes(), 6))


def page_with_layer(stock, page, image, prepend, append):
    number, start, length, content_start, content_end, insert = PAGE_LAYOUT[page - 1]
    old = stock[start:start+length]
    contents = old[content_start:content_end]
    require(old.startswith(f'{number} 0 obj'.encode('ascii')) and old.endswith(b'endobj')
            and old[content_start-10:content_start] == b'/Contents '
            and re.fullmatch(rb'[1-9][0-9]* 0 R', contents) is not None
            and old[insert-11:insert] == b'/XObject <<' and LAYER not in old,
            'The captured stock page does not match its object layout')
    references = f'[ {prepend} 0 R '.encode('ascii') + contents + f' {append} 0 R ]'.encode('ascii')
    resource = b' ' + LAYER + f' {image} 0 R '.encode('ascii')
    return number, old[:content_start] + references + old[content_end:insert] + resource + old[insert:]


def draw(change):
    left, top, right, bottom = change.bounds
    require(0 <= left < right <= PIXELS[0] and 0 <= top < bottom <= PIXELS[1]
            and change.colors.size == change.alpha.size == (right-left, bottom-top)
            and change.colors.mode == 'RGB' and change.alpha.mode == 'L',
            'Unexpected rebuilt devbook layer dimensions')
    x, y = left / 2, POINTS[1] - bottom / 2
    width, height = (right - left) / 2, (bottom - top) / 2
    return (f'Q\n/Artifact BMC\nq\n{x:g} {y:g} {width:g} {height:g} re W n\n'
            f'{width:g} 0 0 {height:g} {x:g} {y:g} cm\n'
            f'{LAYER.decode("ascii")} Do\nQ\nEMC\n').encode('ascii')


def build_appendix(stock, changes):
    trailer = TRAILER.search(stock[-256:])
    require(trailer is not None and int(trailer[3]) == STOCK_XREF
            and stock[STOCK_XREF:STOCK_XREF + 4] == b'xref',
            'Unexpected captured stock cross-reference trailer')
    require(0 < len(changes) <= PAGES and all(type(page) is int and 1 <= page <= PAGES for page in changes),
            'Invalid printable devbook page selection')
    output = bytearray(b'\n')
    offsets = {}

    def add(number, raw):
        require(number not in offsets and len(output) + len(raw) + 1 <= MAX_APPENDIX,
                'Prepared devbook appendix exceeds its output bound')
        offsets[number] = STOCK_SIZE + len(output)
        output.extend(raw)
        output.extend(b'\n')

    next_object = FIRST_NEW_OBJECT
    for page, change in sorted(changes.items()):
        paint = draw(change)
        mask, image, prepend, append = range(next_object, next_object + 4)
        next_object += 4
        add(mask, object_bytes(mask, image_body(change.alpha)))
        add(image, object_bytes(image, image_body(change.colors, mask=mask)))
        add(prepend, object_bytes(prepend, stream(b'', b'q\n')))
        add(append, object_bytes(append, stream(b'', paint)))
        add(*page_with_layer(stock, page, image, prepend, append))
    new_xref = STOCK_SIZE + len(output)
    output.extend(b'xref\n')
    for _, sequence in groupby(enumerate(sorted(offsets)), key=lambda pair: pair[1] - pair[0]):
        ids = [number for _, number in sequence]
        output.extend(f'{ids[0]} {len(ids)}\n'.encode('ascii'))
        for number in ids:
            output.extend(f'{offsets[number]:010d} 00000 n \n'.encode('ascii'))
    output.extend(f'trailer\n<< /Size {next_object} /Root {STOCK_CATALOG} 0 R /Prev {STOCK_XREF} /ID [ '.encode('ascii')
                  + trailer[1] + b' ' + trailer[2]
                  + f' ] >>\nstartxref\n{new_xref}\n%%EOF\n'.encode('ascii'))
    require(len(output) <= MAX_APPENDIX, 'Prepared devbook appendix exceeds its output bound')
    return bytes(output)


def write_captured_changes(stock, destination, changes):
    original = stock.read(STOCK_SIZE + 1)
    require(len(original) == STOCK_SIZE and sha256(original).hexdigest() == STOCK_SHA,
            'Unqualified captured development book')
    appendix = build_appendix(original, changes) if changes else b''
    with destination.open('xb') as output:
        output.write(original)
        output.write(appendix)
    return len(changes)
