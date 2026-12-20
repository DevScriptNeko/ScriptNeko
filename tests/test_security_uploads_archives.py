"""Audit payloads are small, inert and run only in temporary storage."""
from io import BytesIO
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.dom import minidom
import zipfile

from scriptneko.adapters.project_archives import ProjectArchives
from scriptneko.formats.contracts import FormatError
from scriptneko.formats.xml_format import XmlFormat
from scriptneko.formats.zip_workbook import _odf_value, _xlsx_string, load_zip_workbook, TABLE, TEXT, OFFICE, SS
from scriptneko.services.projects import ProjectError


def packed(name='safe.txt', data=b'hello', *, compression=zipfile.ZIP_STORED, mode=None):
    with BytesIO() as target:
        with zipfile.ZipFile(target, 'w') as archive:
            item = zipfile.ZipInfo(name)
            item.compress_type = compression
            if mode is not None:
                item.create_system = 3
                item.external_attr = mode << 16
            archive.writestr(item, data)
        return target.getvalue()


def odf_cell(content):
    return minidom.parseString(f'<table:table-cell xmlns:table="{TABLE}" xmlns:text="{TEXT}" '
                              f'xmlns:office="{OFFICE}" office:value-type="string">{content}</table:table-cell>')


class ArchiveSecurityTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archives = ProjectArchives(self.root / 'projects', max_files=10, max_bytes=4096)

    def reject(self, payload, code='invalid'):
        with self.assertRaises(ProjectError) as caught:
            with self.archives.stage(BytesIO(payload)):
                self.fail('Unsafe source ZIP accepted')
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(list(self.archives.root.iterdir()), [])
        self.assertEqual(list(self.root.glob('project-import-*')), [])

    def test_memory_heavy_zip_methods_rejected_before_decoder(self):
        for method in (zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2):
            with self.subTest(method=method):
                payload = packed(compression=method)
                with patch('zipfile.ZipFile.open', side_effect=AssertionError('Decoder must not run')):
                    self.reject(payload)

    def test_nonregular_unix_members_are_not_materialized(self):
        for kind in (stat.S_IFLNK, stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK):
            with self.subTest(kind=kind):
                self.reject(packed(mode=kind | 0o600))

    def test_windows_traversal_devices_ads_and_aliases_reject_before_write(self):
        for name in ('../outside.txt', '..\\outside.txt', 'C:/outside.txt', '//server/share',
                     '\\\\server\\share', 'entry.txt:stream', 'CON.txt', 'COM¹.txt',
                     'folder./entry.txt', 'folder /entry.txt', 'entry.txt.', 'entry.txt '):
            with self.subTest(name=name):
                self.reject(packed(name))
        self.assertFalse((self.root / 'outside.txt').exists())

    def test_bounded_expansion_fails_and_does_not_publish(self):
        self.reject(packed(data=b'x' * 4097, compression=zipfile.ZIP_DEFLATED), 'too_large')

    def test_store_and_deflate_remain_supported(self):
        for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            with self.subTest(method=method), self.archives.stage(BytesIO(packed(compression=method))) as staged:
                self.assertEqual((staged.content / 'safe.txt').read_bytes(), b'hello')


class WorkbookTextSecurityTests(unittest.TestCase):
    def reject(self, cell):
        with self.assertRaises(FormatError) as caught:
            _odf_value(cell.documentElement)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')
    def test_odf_whitespace_count_cannot_expand_beyond_cell_budget(self):
        with odf_cell('<text:p><text:s text:c="1000000"/></text:p>') as cell:
            self.reject(cell)

    def test_odf_budget_is_shared_across_nodes_and_paragraphs(self):
        for content in ('<text:p><text:s text:c="20000"/><text:s text:c="20000"/></text:p>',
                        '<text:p><text:s text:c="20000"/></text:p><text:p><text:s text:c="20000"/></text:p>'):
            with self.subTest(content=content), odf_cell(content) as cell:
                self.reject(cell)

    def test_odf_utf16_units_include_astral_characters(self):
        with odf_cell('<text:p>' + '\U0001f600' * 16384 + '</text:p>') as cell:
            self.reject(cell)

    def test_cell_boundary_and_existing_whitespace_are_preserved(self):
        content = '<text:p><text:s text:c="32764"/><text:tab/><text:line-break/>x</text:p>'
        with odf_cell(content) as cell:
            self.assertEqual(_odf_value(cell.documentElement), ' ' * 32764 + '\t\nx')

    def test_xlsx_rich_text_fragments_share_the_same_cell_budget(self):
        source = f'<si xmlns="{SS}"><r><t>' + 'x' * 20000 + '</t></r><r><t>' + 'x' * 20000 + '</t></r></si>'
        with minidom.parseString(source) as cell, self.assertRaises(FormatError) as caught:
            _xlsx_string(cell.documentElement, SS)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_xlsx_duplicate_inline_fragments_cannot_reset_cell_budget(self):
        import test_spreadsheet_formats as fixtures
        with zipfile.ZipFile(BytesIO(fixtures.xlsx())) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        fragment = '<is><t>' + 'x' * 20000 + '</t></is>'
        members['xl/worksheets/sheet1.xml'] = (f'<worksheet xmlns="{SS}"><sheetData><row r="1">'
            '<c r="A1" t="inlineStr">' + fragment * 2 + '</c></row></sheetData></worksheet>')
        with self.assertRaises(FormatError) as caught:
            load_zip_workbook(fixtures.package(members), 'xlsx')
        self.assertEqual(caught.exception.diagnostic.code, 'limit')


class XmlSecurityTests(unittest.TestCase):
    config = {'base_unit_xpath': './/entry', 'id_source': '@id', 'source_path': 'source'}

    def test_deep_source_xml_is_rejected_before_recursive_dom_walk(self):
        data = ('<root>' + '<nested>' * 1200 + '<entry id="one"><source>Hello</source></entry>'
                + '</nested>' * 1200 + '</root>').encode()
        with self.assertRaises(FormatError) as caught:
            XmlFormat().parse(data, self.config)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_deep_inline_translation_is_rejected_before_recursive_signature_walk(self):
        format = XmlFormat()
        document = format.parse(b'<root><entry id="one"><source>Hi <b/>!</source></entry></root>', self.config)
        value = '<nested>' * 1200 + '<b/>' + '</nested>' * 1200
        with self.assertRaises(FormatError) as caught:
            format.render(document, {'one': value}, self.config)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_source_dtd_and_external_entities_are_rejected_in_supported_encodings(self):
        content = '<!DOCTYPE root [<!ENTITY leak SYSTEM "file:///nonexistent-audit-secret">]><root/>'
        for encoding in ('utf-8-sig', 'utf-16', 'utf-32'):
            with self.subTest(encoding=encoding), self.assertRaises(FormatError) as caught:
                XmlFormat().parse(content.encode(encoding), self.config)
            self.assertEqual(caught.exception.diagnostic.code, 'xml_dtd')

    def test_element_limit_is_applied_before_dom_construction(self):
        with patch('scriptneko.formats.xml_security.MAX_XML_ELEMENTS', 3), \
                patch('scriptneko.formats.xml_format.ET.fromstring', side_effect=AssertionError('DOM must not run')), \
                self.assertRaises(FormatError) as caught:
            XmlFormat().parse(b'<root><a/><b/><c/></root>', self.config)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_xml_byte_limit_is_checked_before_decoding(self):
        with patch('scriptneko.formats.xml_format.MAX_XML_BYTES', 8), \
                patch('scriptneko.formats.xml_format.Text.decode', side_effect=AssertionError('Decode must not run')), \
                self.assertRaises(FormatError) as caught:
            XmlFormat().parse(b'<root>more than eight bytes</root>', self.config)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_128_level_boundary_remains_supported(self):
        value = b'<root>' + b'<nested>' * 127 + b'</nested>' * 127 + b'</root>'
        self.assertEqual(XmlFormat().parse(value, self.config).units, ())


class RenderSecurityTests(unittest.TestCase):
    def test_aggregate_translation_bytes_are_bounded_before_adapter_render(self):
        from scriptneko.formats.builtins import default_registry
        registry = default_registry()
        config = {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/source'}]}}
        document = registry.parse('json', b'{"entries":[{"id":"one","source":"Hello"},{"id":"two","source":"Hi"}]}', config)
        with patch('scriptneko.formats.registry.MAX_DOCUMENT_BYTES', 8, create=True), \
                patch.object(registry.get('json'), 'render', side_effect=AssertionError('Renderer must not run')), \
                self.assertRaises(FormatError) as caught:
            registry.render(document, {'one': '\u00e9' * 3, 'two': '\u00e9' * 3}, config)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')


if __name__ == '__main__':
    unittest.main()
