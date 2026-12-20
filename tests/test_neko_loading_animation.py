"""The loading artwork keeps the supplied vectors and animates only its groups."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from derive_neko_loading import derive, derive_static

SVG = '{http://www.w3.org/2000/svg}'


class LoadingArtworkTests(unittest.TestCase):
    def test_derivatives_preserve_all_original_paths_and_separate_groups(self):
        source = (ROOT / 'appearance/neko/neko-loading-source.svg').read_bytes()
        original = ET.fromstring(source)
        animated = ET.fromstring(derive(source))
        static = ET.fromstring(derive_static(source))
        paths = lambda root: [dict(item.attrib) for item in root.iter(SVG + 'path')]
        self.assertEqual(paths(animated), paths(original))
        self.assertEqual(paths(static), paths(original))
        paw = next(item for item in animated if item.get('class') == 'neko-paw')
        wheel = next(item for item in animated if item.get('class') == 'neko-wheel')
        self.assertEqual(dict(paw[0].attrib), dict(original[0].attrib))
        self.assertEqual(len(wheel), 5)
        self.assertEqual([dict(item.attrib) for item in wheel],
                         [dict(item.attrib) for item in list(original)[16:21]])
        self.assertFalse(list(animated.iter(SVG + 'mask')))
        style = next(item.text for item in animated if item.tag == SVG + 'style')
        self.assertIn('prefers-reduced-motion', style)
        self.assertIn('neko-paw-wave', style)
        self.assertIn('neko-wheel-turn', style)
        self.assertEqual(derive(source), (ROOT / 'appearance/neko/neko-loading.svg').read_bytes())
        self.assertEqual(derive_static(source), (ROOT / 'appearance/neko/neko-loading-static.svg').read_bytes())

    def test_web_mark_uses_the_complete_cat_and_gamepad_logo(self):
        canonical = (ROOT / 'appearance/neko/logo-transparent.svg').read_bytes()
        mark = (ROOT / 'static/favicon.svg').read_bytes()
        self.assertEqual(mark, canonical)
        svg = ET.fromstring(mark)
        self.assertEqual(svg.attrib.get('viewBox'), '0 0 1000 966')
        self.assertEqual(len(list(svg.iter(SVG + 'path'))), 30)
        self.assertFalse(any(el.tag not in {SVG + 'svg', SVG + 'path'}
                             for el in svg.iter()))

    def test_changed_source_is_not_animated_without_review(self):
        source = (ROOT / 'appearance/neko/neko-loading-source.svg').read_bytes()
        with self.assertRaises(ValueError):
            derive(source + b' ')


if __name__ == '__main__':
    unittest.main()
