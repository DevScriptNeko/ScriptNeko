"""Derive display and mascot SVGs from the unchanged original logo vectors.

The source artwork stays byte-for-byte intact. Its third path paints white
outside a rounded contour, over a full-canvas purple first path. Remove only
that outer paint and reuse its exact inner contour for the purple background.
Interior paths stay at their original paint level, avoiding clip/group
antialiasing changes. Every other original path is retained byte-for-byte.
No recoloring, coordinate changes, rasterization or white-cat removal occurs.

The mascot variant omits both background paths and keeps all 29 interior paths.
Both variants retain the original viewBox, coordinates, colors and proportions.

Run this file to regenerate appearance/neko/logo-transparent.svg, or add
--variant mascot for appearance/neko/logo-mascot.svg. --check verifies the
chosen derivative without writing. Only the reviewed source hash is accepted,
so a future artwork change requires an explicit review.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

SOURCE_SHA256 = 'fb32278916e76f73e263b5a4a1952245b419be183296c2cd644f21025ee5c1fe'
SVG = '{http://www.w3.org/2000/svg}'


def derive(source, *, variant='display'):
    """Return a deterministic vector derivative of the reviewed source bytes."""
    if variant not in ('display', 'mascot'):
        raise ValueError('Unknown logo derivative variant')
    if sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError('Logo source differs from the reviewed original; inspect its geometry first')
    document = ET.fromstring(source)
    paths = list(document)
    if (document.tag != SVG + 'svg' or document.attrib != {'viewBox': '0 0 1000 966'}
            or len(paths) != 31 or any(path.tag != SVG + 'path' for path in paths)):
        raise ValueError('Unexpected logo SVG structure')
    canvas, outside = paths[0], paths[2]
    contours = re.split(r'(?<=Z)\s+(?=M)', outside.attrib['d'])
    if (len(contours) != 2 or contours[0] != canvas.attrib['d'].strip()
            or outside.attrib != {'d': outside.attrib['d'], 'transform': 'translate(0,0)',
                                  'style': 'fill: #FDFDFD;'}):
        raise ValueError('Expected the original white exterior and its exact rounded contour')
    spans = list(re.finditer(rb'<path\b[^<>]*/>', source))
    if len(spans) != len(paths):
        raise ValueError('Unexpected path serialization')
    opening = source[:spans[0].start()]
    closing = source[spans[-1].end():]
    background = ('<path d=' + quoteattr(contours[1])
                  + ' transform="translate(0,0)" style="fill: #673AFB;"/>').encode('ascii')
    remaining = b''.join(match.group() for index, match in enumerate(spans) if index not in (0, 2))
    return opening + (background if variant == 'display' else b'') + remaining + closing


def main(argv=None):
    root = Path(__file__).resolve().parents[1]
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=root / 'appearance/neko/logo.svg')
    parser.add_argument('--variant', choices=('display', 'mascot'), default='display')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    if args.output is None:
        filename = 'logo-mascot.svg' if args.variant == 'mascot' else 'logo-transparent.svg'
        args.output = root / 'appearance/neko' / filename
    try:
        if args.source.resolve() == args.output.resolve():
            raise ValueError('The original source cannot be overwritten')
        content = derive(args.source.read_bytes(), variant=args.variant)
        if args.check:
            if not args.output.is_file() or args.output.read_bytes() != content:
                raise ValueError('Transparent logo is missing or stale; regenerate it')
        else:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_bytes(content)
        print(('Verified' if args.check else 'Generated') + ': ' + str(args.output))
        print('SHA-256: ' + sha256(content).hexdigest())
    except (OSError, ValueError, ET.ParseError) as error:
        parser.exit(1, str(error) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
