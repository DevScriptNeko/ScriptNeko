"""Animate the separate paw and loading ring in the owner's SVG."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA256 = '120902319af90c5eb42fb3eb18dff5a404a03a3059be54a2962a8e2e6e35e115'
SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)


def parse_source(source):
    if sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError('Inspect changed source artwork before updating the animation')
    tag = lambda name: '{' + SVG + '}' + name
    root = ET.fromstring(source)
    items = list(root)
    if (root.tag != tag('svg') or root.get('viewBox') != '0 0 2048 1698'
            or len(items) != 22 or items[0].tag != tag('g')
            or any(item.tag != tag('path') for item in items[1:])
            or len(items[0]) != 2 or any(item.tag != tag('g') for item in items[0])):
        raise ValueError('Unexpected source artwork structure')
    return root, items


def derive_static(source):
    root, _paths = parse_source(source)
    return (ET.tostring(root, encoding='unicode') + '\n').encode('utf-8')


def derive(source):
    tag = lambda name: '{' + SVG + '}' + name
    root, items = parse_source(source)
    # Wrap the supplied paw group instead of overriding its existing transform.
    # The body follows it in paint order and hides the shoulder joint naturally.
    original_paw = items[0]
    root.remove(original_paw)
    paw = ET.Element(tag('g'), {'class': 'neko-paw'})
    paw.append(original_paw)
    root.insert(0, paw)
    # These five contiguous paths make the loading ring; preserve their order.
    ring = ET.Element(tag('g'), {'class': 'neko-wheel'})
    for item in items[16:21]:
        root.remove(item)
        ring.append(item)
    root.insert(list(root).index(items[21]), ring)
    style = ET.Element(tag('style'))
    style.text = ('@keyframes neko-paw-wave { 0%, 100% { transform: rotate(0deg); } '
                  '50% { transform: rotate(-5deg); } } '
                  '@keyframes neko-wheel-turn { to { transform: rotate(360deg); } } '
                  '.neko-paw { transform-origin: 930px 980px; animation: neko-paw-wave 1.4s ease-in-out infinite; } '
                  '.neko-wheel { transform-origin: 1619px 1080px; animation: neko-wheel-turn 2.6s linear infinite; } '
                  '@media (prefers-reduced-motion: reduce) { .neko-paw, .neko-wheel { animation: none; } }')
    root.insert(0, style)
    # ElementTree emits only the parsed paths; the external SVG 1.1 DOCTYPE
    # is intentionally not included in the browser-served derivative.
    return (ET.tostring(root, encoding='unicode') + '\n').encode('utf-8')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    source = ROOT / 'appearance/neko/neko-loading-source.svg'
    raw = source.read_bytes()
    outputs = {'neko-loading.svg': derive(raw), 'neko-loading-static.svg': derive_static(raw)}
    for name, result in outputs.items():
        target = ROOT / 'appearance/neko' / name
        if args.check:
            if target.read_bytes() != result:
                raise ValueError('Mascot does not match its source and derivation: ' + name)
        else:
            target.write_bytes(result)
        print(f'{"Verified" if args.check else "Generated"}: {target} ({sha256(result).hexdigest()})')


if __name__ == '__main__':
    main()
