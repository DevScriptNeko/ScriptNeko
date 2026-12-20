"""The display derivative keeps original vectors and only removes the exterior."""
from hashlib import sha256
import importlib.util
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('derive_brand_logo', ROOT / 'tools/derive_brand_logo.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class BrandLogoDerivativeTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / 'appearance/neko/logo.svg').read_bytes()
        self.derived = helper.derive(self.source)

    def test_reviewed_source_and_checked_in_derivative_are_reproducible(self):
        self.assertEqual(sha256(self.source).hexdigest(), helper.SOURCE_SHA256)
        self.assertEqual(self.derived, helper.derive(self.source))
        self.assertEqual(self.derived, (ROOT / 'appearance/neko/logo-transparent.svg').read_bytes())
        self.assertEqual(sha256(self.derived).hexdigest(),
                         '0105f28432c935d63f2e0ef9941738cd368cd69fb6b08a37423ccd58a59ab277')

    def test_mascot_has_exact_twenty_nine_original_interior_vectors_without_either_background(self):
        mascot = helper.derive(self.source, variant='mascot')
        self.assertEqual(mascot, (ROOT / 'appearance/neko/logo-mascot.svg').read_bytes())
        original = re.findall(rb'<path\b[^<>]*/>', self.source)
        self.assertEqual(re.findall(rb'<path\b[^<>]*/>', mascot), original[1:2] + original[3:])
        document = ET.fromstring(mascot)
        source = ET.fromstring(self.source)
        self.assertEqual(document.attrib, source.attrib)
        self.assertEqual(len(document), 29)
        self.assertTrue(all(element.tag == helper.SVG + 'path' for element in document))
        self.assertEqual([element.attrib for element in document],
                         [element.attrib for index, element in enumerate(source) if index not in (0, 2)])
        with self.assertRaises(ValueError):
            helper.derive(self.source, variant='unknown')

    def test_all_twenty_nine_interior_path_bytes_and_attributes_are_unchanged(self):
        original = re.findall(rb'<path\b[^<>]*/>', self.source)
        derived = ET.fromstring(self.derived)
        self.assertEqual(len(derived), 30)
        self.assertEqual(re.findall(rb'<path\b[^<>]*/>', self.derived)[1:], original[1:2] + original[3:])
        source = list(ET.fromstring(self.source))
        self.assertEqual([path.attrib for path in list(derived)[1:]],
                         [path.attrib for i, path in enumerate(source) if i not in (0, 2)])

    def test_exact_exterior_hole_replaces_only_canvas_and_viewbox_aspect_is_retained(self):
        source, derived = ET.fromstring(self.source), ET.fromstring(self.derived)
        self.assertEqual(source.attrib, derived.attrib)
        contours = re.split(r'(?<=Z)\s+(?=M)', source[2].attrib['d'])
        self.assertEqual(derived[0].attrib, {'d': contours[1], 'transform': source[2].attrib['transform'],
                                           'style': source[0].attrib['style']})
        self.assertTrue(all(element.tag == helper.SVG + 'path' for element in derived))
        self.assertFalse(any(element.tag == helper.SVG + 'image' for element in derived.iter()))

    def test_changed_or_unreviewed_source_is_rejected(self):
        for content in (self.source + b' ', self.source.replace(b'#FBFBFB', b'#000000'), b'<svg/>'):
            with self.subTest(content=content[:25]), self.assertRaises(ValueError):
                helper.derive(content)

    def test_cli_never_overwrites_source_and_check_does_not_modify_output(self):
        with TemporaryDirectory() as temporary:
            source, output = Path(temporary) / 'source.svg', Path(temporary) / 'display.svg'
            source.write_bytes(self.source)
            self.assertEqual(helper.main(['--source', str(source), '--output', str(output)]), 0)
            before = output.stat().st_mtime_ns
            self.assertEqual(helper.main(['--source', str(source), '--output', str(output), '--check']), 0)
            self.assertEqual(output.stat().st_mtime_ns, before)
            self.assertEqual(source.read_bytes(), self.source)
            mascot = Path(temporary) / 'mascot.svg'
            self.assertEqual(helper.main(['--source', str(source), '--output', str(mascot),
                                          '--variant', 'mascot']), 0)
            self.assertEqual(mascot.read_bytes(), helper.derive(self.source, variant='mascot'))
            with self.assertRaises(SystemExit) as failure:
                helper.main(['--source', str(source), '--output', str(source)])
            self.assertEqual(failure.exception.code, 1)
            self.assertEqual(source.read_bytes(), self.source)


if __name__ == '__main__':
    unittest.main()
