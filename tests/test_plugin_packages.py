"""Untrusted package boundaries, disabled publication, catalog pinning and ACL."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import socket
import stat
import struct
import tempfile
from unittest.mock import Mock, patch
import unittest
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import test_plugin_app as fixture
from plugin_manager import PluginManager
from scriptneko.adapters.plugin_downloads import download, public_url
from scriptneko.adapters.plugin_packages import inspect_archive, catalog_document, MAX_ZIP
from scriptneko.services.projects import ProjectError


def manifest(**patches):
    return dict(id='community_example', name='Community example', version='1.0.0',
                api_version=2, capabilities=[], enabled_by_default=True) | patches


def package(*, value=None, extras=(), prefix=''):
    payload = BytesIO()
    with ZipFile(payload, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr(prefix + 'plugin.json', json.dumps(value or manifest()))
        archive.writestr(prefix + 'plugin.py', 'raise RuntimeError("INSTALLATION MUST NEVER EXECUTE THIS FILE")')
        for name, content in extras:
            archive.writestr(name, content)
    return payload.getvalue()


class ArchiveTests(unittest.TestCase):
    def inspect(self, payload):
        with tempfile.TemporaryDirectory() as directory:
            return inspect_archive(payload, Path(directory))

    def test_root_and_single_wrapper_packages_are_supported(self):
        for prefix in ('', 'community_example/'):
            with self.subTest(prefix=prefix):
                self.assertEqual(self.inspect(package(prefix=prefix))['id'], 'community_example')

    def test_traversal_absolute_ads_device_names_and_backslashes_are_rejected(self):
        for name in ('../outside.py', '/absolute', 'C:/outside.py', 'file.py:stream', 'NUL.txt',
                     'COM1', 'COM¹.txt', 'LPT².py', 'CONIN$', 'CONOUT$', 'folder/../escape', 'folder./file', 'folder /file'):
            with self.subTest(name=name), self.assertRaises(ProjectError):
                self.inspect(package(extras=[(name, b'bad')]))
        # ZipInfo normalizes Windows separators while writing; construct the
        # hostile bytes in both local and central headers instead.
        backslash = package(extras=[('folder/file', b'bad')]).replace(b'folder/file', b'folder\\file')
        with self.assertRaises(ProjectError):
            self.inspect(backslash)

    def test_symlink_and_case_collisions_are_rejected(self):
        link = ZipInfo('link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in ([(link, '../outside')], [('PLUGIN.PY', 'shadow')], [('plugin.py/subfile', 'bad')]):
            with self.subTest(extra=str(extra)), self.assertRaises(ProjectError):
                self.inspect(package(extras=extra))

    def test_duplicate_manifest_missing_entrypoint_unsupported_sdk_and_multiple_roots(self):
        for payload in (
            package(extras=[('other/plugin.json', '{}')]),
            package(value=manifest(entrypoint='missing.py')),
            package(value=manifest(min_sdk='2.999.0')),
            package(value=manifest(id='con')),
            package(value=manifest(formats=['elsewhere:text'], capabilities=['formats'])),
            package(prefix='wrapper/', extras=[('outside.txt', 'bad')]),
        ):
            with self.subTest(size=len(payload)), self.assertRaises(ProjectError):
                self.inspect(payload)

    def test_zip_bombs_member_count_invalid_crc_and_invalid_json_are_rejected(self):
        bomb = package(extras=[('bomb.dat', b'x' * (2 * 1024 * 1024))])
        excessive = package(extras=[(f'x/{i}', '') for i in range(4097)])
        invalid = bytearray(package())
        invalid[48] ^= 0x80
        for payload in (bomb, excessive, bytes(invalid), b'not a zip'):
            with self.subTest(size=len(payload)), self.assertRaises(ProjectError):
                self.inspect(payload)
        self.assertEqual(MAX_ZIP, 64 * 1024 * 1024)

    def test_zip64_cannot_override_the_bounded_central_directory_scan(self):
        # A small EOCD can name one decoy entry whose comment hides a ZIP64
        # locator. stdlib then reads a different, potentially enormous index.
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as archive:
            archive.writestr('a.txt', 'a')
            archive.writestr('b.txt', 'b')
        raw = buffer.getvalue()
        end = raw.rfind(b'PK\x05\x06')
        _, _, _, _, count, _, offset, _ = struct.unpack_from('<4s4H2LH', raw, end)
        header = bytearray(raw[offset:offset + 46])
        struct.pack_into('<3H', header, 28, 1, 0, 76)
        decoy = bytes(header) + b'z'
        zip64_at = end + len(decoy)
        zip64 = struct.pack('<4sQ2H2L4Q', b'PK\x06\x06', 44, 45, 45, 0, 0,
                            count + 1, count + 1, zip64_at - offset, offset)
        locator = struct.pack('<4sLQL', b'PK\x06\x07', 0, zip64_at, 1)
        footer = struct.pack('<4s4H2LH', b'PK\x05\x06', 0, 0, 1, 1, len(decoy) + 76, end, 0)
        payload = raw[:end] + decoy + zip64 + locator + footer
        with ZipFile(BytesIO(payload)) as archive:
            self.assertEqual(len(archive.infolist()), 3)
        with patch('scriptneko.adapters.plugin_packages.ZipFile') as parser, self.assertRaises(ProjectError):
            self.inspect(payload)
        parser.assert_not_called()


class DownloadsTests(unittest.TestCase):
    def test_only_direct_public_https_urls_are_accepted(self):
        for url in ('http://example.com/catalog.json', 'file:///c:/plugin.zip', 'https://u:p@example.com/x',
                    'https://example.com:8443/x', 'https://example.com/x#fragment', 'https://example.com/\r\nHost: x'):
            with self.subTest(url=url), self.assertRaises(ProjectError):
                public_url(url)

    def test_private_mixed_and_multicast_dns_peers_never_open_a_socket(self):
        for addresses in (['127.0.0.1'], ['::1'], ['169.254.169.254'], ['10.1.2.3'],
                          ['93.184.216.34', '192.168.1.1'], ['224.0.0.1'], ['::ffff:127.0.0.1'],
                          ['fec0::1'], ['64:ff9b::7f00:1']):
            peers = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 443)) for address in addresses]
            with self.subTest(addresses=addresses), patch('socket.getaddrinfo', return_value=peers), \
                    patch('socket.create_connection') as connect, self.assertRaises(ProjectError):
                download('https://example.org/catalog.json', limit=100)
            connect.assert_not_called()

    def test_pinned_socket_tls_hostname_redirect_encoding_and_size_guards(self):
        def attempt(status=200, encoding='identity', length=None, data=b'{}'):
            response = Mock(status=status)
            response.getheader.side_effect = lambda name, default=None: {'Content-Encoding':encoding, 'Content-Length':length}.get(name, default)
            response.read.side_effect = [data, b'']
            connection, raw, tls = Mock(), Mock(), Mock()
            connection.getresponse.return_value = response
            connection.sock = tls
            context = Mock()
            context.wrap_socket.return_value = tls
            with patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]), \
                    patch('socket.create_connection', return_value=raw) as connect, \
                    patch('ssl.create_default_context', return_value=context), \
                    patch('http.client.HTTPSConnection', return_value=connection):
                result = download('https://example.org/catalog.json', limit=100)
            self.assertEqual(connect.call_args.args[0], ('93.184.216.34', 443))
            context.wrap_socket.assert_called_once_with(raw, server_hostname='example.org')
            return result
        self.assertEqual(attempt(), b'{}')
        for kwargs in (dict(status=302), dict(encoding='gzip'), dict(length='101'), dict(data=b'x'*101)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ProjectError):
                attempt(**kwargs)

    def test_catalog_requires_versioned_schema_unique_ids_https_and_hash(self):
        row = dict(id='example', name='Example', version='1.0.0', url='https://example.org/example.zip', size=12, sha256='a'*64)
        self.assertEqual(len(catalog_document(json.dumps(dict(schema_version=1, plugins=[row])).encode())), 1)
        for rows in ([row, row], [row | {'sha256':'bad'}], [row | {'url':'http://example.org/plugin.zip'}], [row | {'size':True}]):
            with self.subTest(rows=rows), self.assertRaises(ProjectError):
                catalog_document(json.dumps(dict(schema_version=1, plugins=rows)).encode())


class DistributionDiscoveryTests(unittest.TestCase):
    def write(self, root, identity, version='1.0.0'):
        directory = root / identity
        directory.mkdir(parents=True)
        (directory / 'plugin.json').write_text(json.dumps(manifest(id=identity, version=version)), encoding='utf-8')
        (directory / 'plugin.py').write_text('raise AssertionError("discovery executed code")', encoding='utf-8')
        return directory

    def test_bundled_precedence_and_installation_data_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundled, first, second = root / 'bundled', root / 'first', root / 'second'
            self.write(bundled, 'built_in')
            self.write(first / 'plugins', 'community_only')
            self.write(first / 'plugins', 'built_in', '2.0.0')
            manager = PluginManager(bundled, data_root=first / 'plugin_data')
            other = PluginManager(bundled, data_root=second / 'plugin_data')
            self.addCleanup(manager.shutdown)
            self.addCleanup(other.shutdown)
            self.assertEqual(set(manager.records), {'built_in', 'community_only'})
            self.assertEqual(manager.records['built_in']['manifest']['version'], '1.0.0')
            self.assertEqual(manager.records['built_in']['path'], bundled / 'built_in')
            self.assertEqual([row['directory'] for row in manager.discovery_errors], ['built_in'])
            self.assertEqual(set(other.records), {'built_in'})
            self.assertIs(manager.enabled('community_only'), False)
            self.assertIs(manager.enabled('built_in'), True)
            self.assertTrue(all(record['context'] is None for record in manager.records.values()))

    def test_package_publication_preserves_concurrent_catalog_iterators(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(root, 'first')
            manager = PluginManager(root)
            self.addCleanup(manager.shutdown)
            inventory = iter(manager.records.items())
            target = self.write(root, 'second')
            manager.add_package_record(target, manifest(id='second'))
            self.assertEqual([identity for identity, _ in inventory], ['first'])
            self.assertEqual(set(manager.records), {'first', 'second'})


class PackageHttpTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.bundled_root = Path(directory) / 'plugins'
        self.app = self.enterContext(fixture.application_fixture(plugin_root=self.bundled_root))
        self.runtime = self.app.extensions['scriptneko']
        self.port = self.runtime.plugin_packages.port
        self.plugin_root = self.runtime.plugins.install_root
        self.client = self.app.test_client()
        fixture.authenticate(self.client)

    def preview(self, payload=None):
        return self.client.post('/api/v1/settings/plugin-installations/preview',
            data={'file':(BytesIO(payload or package()), 'example.zip')})

    def test_preview_accepts_zip_with_a_partial_boundary_at_the_parser_chunk_end(self):
        payload = package(extras=((ZipInfo('README.md'), (b'X' * 1000 + b'\r\n') * 215),))
        boundary = 'scriptneko-multipart-regression'
        prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                  'filename="example.zip"\r\nContent-Type: application/zip\r\nX-Test-Padding: ').encode('ascii')
        line_end = b'\r\n\r\n'
        offset = payload.index(b'\r\n', 60 * 1024, 63 * 1024)
        padding = 64 * 1024 - 1 - len(prefix) - len(line_end) - offset
        self.assertGreater(padding, 0)
        body = prefix + b'X' * padding + line_end + payload + f'\r\n--{boundary}--\r\n'.encode('ascii')
        self.assertEqual(body[64 * 1024 - 1:64 * 1024 + 1], b'\r\n')
        response = self.client.post('/api/v1/settings/plugin-installations/preview', data=body,
                                    content_type=f'multipart/form-data; boundary={boundary}')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['sha256'], hashlib.sha256(payload).hexdigest())

    def test_install_requires_review_is_disabled_and_never_executes_code(self):
        value = manifest(min_sdk='2.19.0', capabilities=['formats','image_codecs','game_profiles'],
            formats=['community_example:text'], image_codecs=['community_example:image'], game_profiles=['community_example:game'],
            settings={'api_token':{'type':'secret','label':'Token'}})
        self.runtime.config.update({'PLUGINS':{'community_example':{'enabled':True,'settings':{'api_token':'retained-fixture-secret'}}}})
        with patch.object(self.runtime.plugins, 'load', side_effect=AssertionError('must not execute')):
            response = self.preview(package(value=value))
            self.assertEqual(response.status_code, 200, response.json)
            self.assertFalse((self.plugin_root / value['id']).exists())
            command = {'preview_id':response.json['preview_id']}
            installed = self.client.post('/api/v1/settings/plugin-installations', json=command)
            self.assertEqual(installed.status_code, 200, installed.json)
            self.assertIs(installed.json['enabled'], False)
            self.assertTrue((self.plugin_root / value['id'] / 'plugin.py').is_file())
            self.assertIsNone(self.runtime.plugins.records[value['id']]['context'])
            self.assertIs(self.runtime.config.get('PLUGINS')[value['id']]['enabled'], False)
            self.assertEqual(self.runtime.config.get('PLUGINS')[value['id']]['settings']['api_token'], 'retained-fixture-secret')
            rows = self.client.get('/api/v1/settings/plugins').json['plugins']
            self.assertEqual(len(rows), 1)
            self.assertIs(rows[0]['enabled'], False)
            self.assertNotIn('api_token', rows[0]['values'])
            self.assertEqual(self.runtime.templates.registry.get('community_example:text').plugin_id, value['id'])
            self.assertEqual(self.runtime.game_assets.get_image_codec('community_example:image').plugin_id, value['id'])
            replay = self.client.post('/api/v1/settings/plugin-installations', json=command)
            self.assertIs(replay.json['replayed'], True)
        self.assertFalse(self.bundled_root.exists())
        restarted = PluginManager(self.bundled_root, config_getter=lambda:self.runtime.config,
                                  data_root=self.runtime.paths.root / 'plugin_data')
        self.addCleanup(restarted.shutdown)
        self.assertIs(restarted.enabled(value['id']), False)
        other = PluginManager(self.bundled_root, data_root=self.bundled_root.parent / 'other-profile/plugin_data')
        self.addCleanup(other.shutdown)
        self.assertNotIn(value['id'], other.records)

    def test_existing_plugin_is_not_overwritten_and_discard_cleans_staging(self):
        first = self.preview().json
        second = self.preview().json
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json={'preview_id':first['preview_id']}).status_code, 200)
        before = (self.plugin_root / 'community_example/plugin.py').read_bytes()
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json={'preview_id':second['preview_id']}).status_code, 409)
        self.assertEqual((self.plugin_root / 'community_example/plugin.py').read_bytes(), before)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations/discard',json={'preview_id':second['preview_id']}).status_code, 200)
        self.assertEqual(self.port.previews, {})
        self.assertEqual(list((self.plugin_root / '.install-staging').iterdir()), [])

    def test_catalog_download_checks_hash_size_and_manifest_identity(self):
        payload = package()
        row = dict(id='community_example', name='Example', version='1.0.0', url='https://example.org/plugin.zip',
                   size=len(payload), sha256=hashlib.sha256(payload).hexdigest())
        catalog = json.dumps(dict(schema_version=1, plugins=[row])).encode()
        self.port.fetch = Mock(side_effect=[catalog, b'wrong bytes', payload])
        response = self.client.post('/api/v1/settings/plugin-repositories/preview',json={'url':'https://example.org/catalog.json'})
        self.assertEqual(response.status_code, 200, response.json)
        command = dict(catalog_id=response.json['catalog_id'], plugin_id='community_example')
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations/from-repository',json=command).status_code, 400)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations/from-repository',json=command).status_code, 200)
        self.assertFalse((self.plugin_root / 'community_example').exists())
        other = package(value=manifest(id='wrong_identity'))
        self.port.catalogs[command['catalog_id']]['rows'][0].update(size=len(other), sha256=hashlib.sha256(other).hexdigest())
        self.port.fetch = Mock(return_value=other)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations/from-repository',json=command).status_code, 400)

    def test_member_csrf_origin_and_revoked_admin_cannot_install(self):
        preview = self.preview().json['preview_id']
        command = dict(preview_id=preview)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json=command,
            headers={'X-CSRF-Token':'wrong'}).status_code, 403)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json=command,
            headers={'Origin':'https://evil.example'}).status_code, 403)
        fixture.authenticate(self.client, admin=False)
        self.assertEqual(self.preview().status_code, 403)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json=command).status_code, 403)
        fixture.authenticate(self.client)
        fixture.data().account_role(2, 'admin')
        fixture.data().account_role(1, 'translator')
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json=command).status_code, 403)
        self.assertFalse((self.plugin_root / 'community_example').exists())

    def test_revocation_during_download_and_body_limits_reject_before_publication(self):
        fixture.data().account_role(2, 'admin')
        def fetch(*args, **kwargs):
            fixture.data().active(1, False)
            return b'{"schema_version":1,"plugins":[]}'
        self.port.fetch = Mock(side_effect=fetch)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-repositories/preview',json={'url':'https://example.org/catalog.json'}).status_code, 401)
        fixture.data().active(1, True)
        fixture.authenticate(self.client)
        self.port.fetch.reset_mock()
        self.assertEqual(self.client.post('/api/v1/settings/plugin-repositories/preview',json={'url':'https://example.org/'+'x'*9000}).status_code, 413)
        self.port.fetch.assert_not_called()

    def test_expired_preview_bounded_previews_and_unknown_fields(self):
        for _ in range(3):
            self.assertEqual(self.preview().status_code, 200)
        self.assertEqual(self.preview().status_code, 409)
        for item in self.port.previews.values():
            item['expires'] = 0
        self.assertEqual(self.preview().status_code, 200)
        self.assertEqual(len(self.port.previews), 1)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations',json={'preview_id':'a'*32,'enabled':True}).status_code, 400)
        self.assertEqual(self.client.post('/api/v1/settings/plugin-installations?enabled=true',json={'preview_id':'a'*32}).status_code, 400)
