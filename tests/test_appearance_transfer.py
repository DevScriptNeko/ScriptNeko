"""Portable drafts preserve both palettes and raster bytes without installing code."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile, ZipInfo
from werkzeug.datastructures import MultiDict

from PIL import Image
from PIL.PngImagePlugin import PngInfo

import test_plugin_app as fixture
from plugin_admin_helpers import StubIdentity
from scriptneko.adapters.appearance_images import AppearanceImages
from scriptneko.adapters.appearance_transfer import AppearanceTransferStore, FORMAT, MANIFEST, MAX_ARCHIVE_BYTES
from scriptneko.services.accounts import AccountError
from scriptneko.services.appearance_customization import default_customization
from scriptneko.services.appearance_transfer import AppearanceTransfer
from scriptneko.services.projects import ProjectError


def picture(color='#9876ab', metadata=False):
    with Image.new('RGB', (180, 90), color) as image, BytesIO() as output:
        if metadata:
            exif = Image.Exif(); exif[270] = 'Private camera data'
            image.save(output, 'JPEG', exif=exif)
        else:
            image.save(output, 'JPEG', quality=88, optimize=True)
        return output.getvalue()


def pack(manifest, images=None, extra=None, manifest_raw=None):
    with BytesIO() as output:
        with ZipFile(output, 'w', ZIP_STORED) as archive:
            archive.writestr(MANIFEST, manifest_raw or json.dumps(manifest))
            for name, data in {**(images or {}), **(extra or {})}.items():
                archive.writestr(name, data)
        return output.getvalue()


class AppearanceTransferTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.images = AppearanceImages(self.root / 'source')
        self.registry = SimpleNamespace(templates={'neko': {'id': 'neko'}})
        self.store = AppearanceTransferStore(self.registry, self.images)
        self.values = {'template': 'neko', 'customization': default_customization()}
        self.values['customization']['palettes'] = {'light': {'primary': '#654321'},
                                                  'dark': {'bg': '#112233', 'text': '#fedcba'}}

    def manifest(self, values=None):
        return {'format': FORMAT, 'version': 1, **deepcopy(values or self.values)}

    def imported(self, archive, store=None):
        target = store or self.store
        return target.publish(target.prepare(BytesIO(archive)))

    def assert_bad(self, content, code='invalid'):
        with self.assertRaises(ProjectError) as error:
            self.store.prepare(BytesIO(content))
        self.assertEqual(error.exception.code, code)

    def test_both_draft_palettes_and_two_images_roundtrip_to_another_installation_losslessly(self):
        for slot, color in [('sidebar', '#123456'), ('topbar', '#abcdef')]:
            identity = self.images.upload(BytesIO(picture(color, metadata=True)))['id']
            self.values['customization']['images'][slot] = identity
        content, filename = self.store.export(self.values)
        self.assertEqual(filename, 'neko_scriptneko_theme.zip')
        with ZipFile(BytesIO(content)) as archive:
            self.assertEqual(set(archive.namelist()), {MANIFEST, *('images/' + value + '.jpg'
                             for value in self.values['customization']['images'].values())})
            manifest = json.loads(archive.read(MANIFEST))
            self.assertEqual(manifest, self.manifest())
            self.assertNotIn('revision', manifest)
        destination = AppearanceImages(self.root / 'destination')
        store = AppearanceTransferStore(self.registry, destination)
        result = self.imported(content, store)
        self.assertEqual(result, {'success': True, 'values': self.values})
        for identity in self.values['customization']['images'].values():
            self.assertEqual(destination.path(identity).read_bytes(), self.images.path(identity).read_bytes())
        # A repeated transfer neither duplicates files nor degrades JPEG pixels.
        self.assertEqual(store.export(result['values'])[0], content)
        self.imported(content, store)
        self.assertEqual(len(list(destination.root.glob('*.jpg'))), 2)

    def test_transparent_png_and_webp_keep_pixels_through_upload_transfer_and_derivatives(self):
        from scriptneko.adapters.image_derivatives import ImageDerivatives

        expected = [(33, 66, 99, 0), (90, 45, 180, 64),
                    (120, 180, 60, 128), (240, 210, 150, 255)]
        for slot, format in [('sidebar', 'PNG'), ('topbar', 'WEBP')]:
            with Image.new('RGBA', (4, 1)) as source, BytesIO() as output:
                source.putdata(expected)
                if format == 'PNG':
                    metadata = PngInfo()
                    metadata.add_text('Comment', 'Private upload metadata')
                    source.save(output, format, pnginfo=metadata)
                else:
                    source.save(output, format, lossless=True, exact=True,
                                xmp=b'Private upload metadata')
                raw = output.getvalue()
            identity = self.images.upload(BytesIO(raw))['id']
            self.values['customization']['images'][slot] = identity
            normalized = self.images.path(identity).read_bytes()
            with Image.open(BytesIO(normalized)) as image:
                self.assertEqual(image.mode, 'RGBA')
                self.assertEqual(list(image.get_flattened_data()), expected)
                self.assertFalse(image.info)
            derivative, mime, _ = ImageDerivatives(self.root / 'cache').thumbnail(normalized, 'cover')
            self.assertEqual(mime, 'image/webp')
            with Image.open(BytesIO(derivative)) as image, image.getchannel('A') as alpha:
                self.assertEqual(list(alpha.get_flattened_data()), [0, 64, 128, 255])
        content, _ = self.store.export(self.values)
        with ZipFile(BytesIO(content)) as archive:
            self.assertEqual(json.loads(archive.read(MANIFEST))['version'], 2)
            self.assertTrue(all(name == MANIFEST or name.endswith('.png') for name in archive.namelist()))
        destination = AppearanceImages(self.root / 'transparent-destination')
        target = AppearanceTransferStore(self.registry, destination)
        result = self.imported(content, target)
        self.assertEqual(result['values'], self.values)
        for identity in self.values['customization']['images'].values():
            self.assertEqual(destination.path(identity).read_bytes(), self.images.path(identity).read_bytes())
        self.assertEqual(target.export(result['values'])[0], content)

    def test_default_images_preserve_null_in_draft_and_do_not_publish_any_file(self):
        content, _ = self.store.export(self.values)
        # A colors-only draft remains importable even when image capacity is full.
        with patch('scriptneko.adapters.appearance_images.MAX_ASSETS', 0):
            self.assertEqual(self.imported(content)['values'], self.values)
        self.assertFalse(self.images.root.exists())
        self.assertEqual(self.store.export(self.values)[0], content)

    def test_palette_and_color_key_transparency_survive_while_opaque_png_keeps_jpeg_storage(self):
        for mode, transparent in (('P', True), ('RGB', True), ('RGBA', False)):
            with self.subTest(mode=mode), Image.new(mode, (2, 1)) as image, BytesIO() as output:
                options = {}
                if mode == 'P':
                    image.putpalette([20, 40, 60, 80, 100, 120] + [0] * 762)
                    image.putdata([0, 1])
                    options['transparency'] = 0
                elif mode == 'RGB':
                    image.putdata([(20, 40, 60), (80, 100, 120)])
                    options['transparency'] = (20, 40, 60)
                else:
                    image.putdata([(20, 40, 60, 255), (80, 100, 120, 255)])
                image.save(output, 'PNG', **options)
                identity = self.images.upload(BytesIO(output.getvalue()))['id']
            with Image.open(self.images.path(identity)) as normalized:
                self.assertEqual(normalized.mode, 'RGBA' if transparent else 'RGB')
                if transparent:
                    with normalized.getchannel('A') as alpha:
                        self.assertEqual(list(alpha.get_flattened_data()), [0, 255])
                    self.assertEqual(list(normalized.get_flattened_data()),
                                     [(20, 40, 60, 0), (80, 100, 120, 255)])

    def test_archive_is_exact_data_contract_not_theme_code_and_rejects_missing_unknown_and_duplicate_fields(self):
        variants = []
        for field, value in [('format', 'other'), ('version', True), ('version', 3), ('template', 'missing')]:
            changed = self.manifest(); changed[field] = value
            variants.append(pack(changed))
        changed = self.manifest(); changed['css'] = 'payload.css'; variants.append(pack(changed))
        changed = self.manifest(); del changed['customization']; variants.append(pack(changed))
        changed = self.manifest(); changed['customization']['palettes']['dark']['bg'] = 'url(javascript:x)'
        variants.append(pack(changed))
        for name in ['../config.json', 'theme.html', 'images/missing.jpg', 'appearance.json/other']:
            variants.append(pack(self.manifest(), extra={name: b'code'}))
        variants.extend([b'not ZIP', pack(self.manifest(), manifest_raw=b'{"version":1,"version":1}'),
                         pack(self.manifest(), manifest_raw=b'{"version":NaN}'),
                         pack(self.manifest(), manifest_raw=b'\xff')])
        for index, content in enumerate(variants):
            with self.subTest(index=index):
                self.assert_bad(content)
        self.assertFalse(self.images.root.exists())

    def test_duplicate_symlink_encrypted_and_code_entries_are_rejected_before_storage(self):
        for mode in ('duplicate', 'symlink', 'encrypted'):
            with BytesIO() as output:
                with ZipFile(output, 'w') as archive:
                    entry = ZipInfo(MANIFEST)
                    if mode == 'symlink':
                        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(entry, json.dumps(self.manifest()))
                    if mode == 'duplicate':
                        with self.assertWarns(UserWarning):
                            archive.writestr(MANIFEST, '{}')
                content = output.getvalue()
            if mode == 'encrypted':
                content = bytearray(content)
                # Set encryption in both local and central headers, without a key.
                content[6] |= 1
                central = content.index(b'PK\x01\x02')
                content[central + 8] |= 1
                content = bytes(content)
            with self.subTest(mode=mode):
                self.assert_bad(content)
        self.assertFalse(self.images.root.exists())

    def test_digest_missing_payload_metadata_and_damaged_rasters_do_not_partially_publish(self):
        from hashlib import sha256
        good = picture(); good_id = sha256(good).hexdigest()
        for bad in (b'not JPEG', picture(metadata=True), good[:-2] + b'\x00\x00',
                    good[:-2] + b'\xff\xfe\x00\x09secret!\xff\xd9'):
            bad_id = sha256(bad).hexdigest()
            values = deepcopy(self.values)
            values['customization']['images'] = {'sidebar': good_id, 'topbar': bad_id}
            content = pack(self.manifest(values), {'images/' + good_id + '.jpg': good,
                                                  'images/' + bad_id + '.jpg': bad})
            with self.subTest(bad=bad[:10]):
                self.assert_bad(content)
                self.assertFalse(self.images.root.exists())
        values = deepcopy(self.values); values['customization']['images']['sidebar'] = good_id
        self.assert_bad(pack(self.manifest(values)))
        self.assert_bad(pack(self.manifest(values), {'images/' + good_id + '.jpg': picture('#111111')}))

    def test_png_transfer_rejects_metadata_damage_disguised_extensions_and_v1_alpha(self):
        from hashlib import sha256

        with Image.new('RGBA', (3, 2), (20, 40, 60, 128)) as image, BytesIO() as output:
            image.save(output, 'PNG')
            good = output.getvalue()
            metadata = PngInfo()
            metadata.add_text('Comment', 'Private text')
            output.seek(0); output.truncate()
            image.save(output, 'PNG', pnginfo=metadata)
            annotated = output.getvalue()
        with Image.new('RGB', (3, 2), '#123456') as image, BytesIO() as output:
            image.save(output, 'PNG')
            rgb = output.getvalue()
        damaged = bytearray(good)
        damaged[29] ^= 1  # Invalid IHDR CRC must fail full decoder verification.
        for content, suffix, version in ((annotated, '.png', 2), (good + b'secret', '.png', 2),
                                         (bytes(damaged), '.png', 2), (rgb, '.png', 2),
                                         (good, '.jpg', 2), (good, '.png', 1)):
            identity = sha256(content).hexdigest()
            values = deepcopy(self.values)
            values['customization']['images']['sidebar'] = identity
            manifest = self.manifest(values); manifest['version'] = version
            with self.subTest(suffix=suffix, version=version, content=content[-12:]):
                self.assert_bad(pack(manifest, {'images/' + identity + suffix: content}))
                self.assertFalse(self.images.root.exists())
        identity = sha256(good).hexdigest()
        values = deepcopy(self.values); values['customization']['images']['sidebar'] = identity
        manifest = self.manifest(values); manifest['version'] = 2
        self.assert_bad(pack(manifest, {'images/' + identity + '.png': good,
                                       'images/' + identity + '.jpg': good}))

    def test_mixed_jpeg_and_png_v2_transfer_keeps_legacy_bytes_and_counts_both_formats(self):
        jpeg = self.images.upload(BytesIO(picture()))['id']
        with Image.new('RGBA', (3, 2), (20, 40, 60, 128)) as image, BytesIO() as output:
            image.save(output, 'PNG')
            png = self.images.upload(BytesIO(output.getvalue()))['id']
        self.values['customization']['images'] = {'sidebar': png, 'topbar': jpeg}
        content, _ = self.store.export(self.values)
        with ZipFile(BytesIO(content)) as archive:
            self.assertEqual(json.loads(archive.read(MANIFEST))['version'], 2)
            self.assertEqual(set(archive.namelist()), {MANIFEST, 'images/' + png + '.png',
                                                      'images/' + jpeg + '.jpg'})
        target = AppearanceImages(self.root / 'mixed-target')
        target.publish_validated({jpeg: self.images.path(jpeg).read_bytes()})
        store = AppearanceTransferStore(self.registry, target)
        with patch('scriptneko.adapters.appearance_images.MAX_ASSETS', 1):
            with self.assertRaises(ProjectError) as error:
                self.imported(content, store)
        self.assertEqual(error.exception.code, 'too_large')
        self.assertFalse(target.path(png).exists())
        result = self.imported(content, store)
        self.assertEqual(store.export(result['values'])[0], content)

    def test_byte_entry_and_storage_limits_apply_to_the_whole_batch(self):
        self.assert_bad(b'x' * (MAX_ARCHIVE_BYTES + 1), 'too_large')
        self.assert_bad(pack(self.manifest(), manifest_raw=b' ' * (16 * 1024 + 1)), 'too_large')
        self.assert_bad(pack(self.manifest(), extra={'a': b'', 'b': b'', 'c': b''}), 'too_large')
        for slot, color in [('sidebar', '#123456'), ('topbar', '#abcdef')]:
            self.values['customization']['images'][slot] = self.images.upload(BytesIO(picture(color)))['id']
        content, _ = self.store.export(self.values)
        destination = AppearanceImages(self.root / 'destination')
        store = AppearanceTransferStore(self.registry, destination)
        with patch('scriptneko.adapters.appearance_images.MAX_ASSETS', 1):
            with self.assertRaises(ProjectError) as error:
                self.imported(content, store)
        self.assertEqual(error.exception.code, 'too_large')
        self.assertEqual(list(destination.root.glob('*')), [])

    def test_failed_publication_rolls_back_new_batch_files_and_can_retry(self):
        for slot, color in [('sidebar', '#123456'), ('topbar', '#abcdef')]:
            self.values['customization']['images'][slot] = self.images.upload(BytesIO(picture(color)))['id']
        content, _ = self.store.export(self.values)
        destination = AppearanceImages(self.root / 'destination')
        store = AppearanceTransferStore(self.registry, destination)
        import os
        replace, calls = os.replace, []
        def fail_second(source, target):
            calls.append(target)
            if len(calls) == 2:
                raise OSError('Disk unavailable')
            replace(source, target)
        with patch('scriptneko.adapters.appearance_images.os.replace', side_effect=fail_second):
            with self.assertRaises(ProjectError) as error:
                self.imported(content, store)
        self.assertEqual(error.exception.code, 'unavailable')
        self.assertEqual(list(destination.root.glob('*')), [])
        self.assertEqual(self.imported(content, store)['values'], self.values)

    def test_revoked_admin_during_prepare_cannot_publish_and_export_also_rechecks_authority(self):
        identity = StubIdentity()
        service = AppearanceTransfer(self.store, identity)
        auth = (1, None, None)
        content, _ = service.export(auth, self.values)
        original = self.store.prepare
        def revoke_after_prepare(stream):
            result = original(stream)
            identity.authorize_credentials = lambda *args: {'role': 'translator'}
            return result
        with patch.object(self.store, 'prepare', side_effect=revoke_after_prepare), \
                patch.object(self.store, 'publish') as publish:
            with self.assertRaises(AccountError):
                service.import_archive(auth, BytesIO(content))
            publish.assert_not_called()
        with patch.object(self.store, 'export') as export:
            with self.assertRaises(AccountError):
                service.export(auth, self.values)
            export.assert_not_called()


class AppearanceTransferHttpTests(fixture.AppTestCase):
    def setUp(self):
        super().setUp()
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.base = '/api/v1/settings/appearance'
        self.values = {'template': 'neko', 'customization': default_customization()}
        self.values['customization']['palettes']['dark']['primary'] = '#123456'

    def export(self, client=None, **kwargs):
        return (client or self.client).post(self.base + '/export', json=self.values, **kwargs)

    def upload(self, content, client=None, **kwargs):
        return (client or self.client).post(self.base + '/import',
                    data={'archive': (BytesIO(content), 'theme.zip')}, **kwargs)

    def test_real_http_exports_unsaved_draft_and_import_only_stages_until_conditional_save(self):
        upload = self.client.post(self.base + '/images', data={'image': (BytesIO(picture()), 'x.jpg')})
        self.assertEqual(upload.status_code, 200)
        self.values['customization']['images']['topbar'] = upload.json['id']
        before = self.runtime.config.get_all()
        revision = self.client.get(self.base).json['revision']
        exported = self.export()
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported.mimetype, 'application/zip')
        self.assertIn('neko_scriptneko_theme.zip', exported.headers['Content-Disposition'])
        imported = self.upload(exported.data)
        self.assertEqual(imported.status_code, 200)
        self.assertEqual(imported.json, {'success': True, 'values': self.values})
        self.assertEqual(self.runtime.config.get_all(), before)
        self.assertEqual(self.client.get(self.base).json['revision'], revision)
        receipt = self.client.post(self.base, json={'revision': revision, 'operation_id': uuid4().hex,
                                                  'values': imported.json['values']})
        self.assertEqual(receipt.status_code, 200)
        self.assertEqual(receipt.json['customization'], self.values['customization'])
        self.assertEqual(self.client.get(self.base).json['customization'], self.values['customization'])

    def test_current_admin_csrf_and_origin_are_required_for_both_transfer_posts(self):
        content = pack({'format': FORMAT, 'version': 1, **self.values})
        member = self.runtime.app.test_client(); fixture.authenticate(member, admin=False)
        for client, status in ((member, 403), (self.runtime.app.test_client(), 401)):
            self.assertEqual(self.export(client=client).status_code, status)
            self.assertEqual(self.upload(content, client=client).status_code, status)
        for headers in ({'X-CSRF-Token': ''}, {'Origin': 'https://outside.example'},
                        {'Sec-Fetch-Site': 'cross-site'}):
            self.assertEqual(self.export(headers=headers).status_code, 403)
            self.assertEqual(self.upload(content, headers=headers).status_code, 403)
        self.assertFalse((self.runtime.paths.root / 'appearance-assets').exists())

    def test_http_exact_payloads_and_byte_limits_reject_without_config_publication(self):
        content = pack({'format': FORMAT, 'version': 1, **self.values})
        before = self.runtime.config.get_all()
        self.assertEqual(self.client.post(self.base + '/export', json={**self.values, 'extra': True}).status_code, 400)
        self.assertEqual(self.client.post(self.base + '/export', data='not JSON').status_code, 415)
        self.assertEqual(self.client.post(self.base + '/export', data=b'x' * 4097,
                         content_type='application/json').status_code, 413)
        self.assertEqual(self.client.post(self.base + '/export?extra=1', json=self.values).status_code, 400)
        self.assertEqual(self.client.post(self.base + '/import?extra=1',
                         data={'archive': (BytesIO(content), 'x.zip')}).status_code, 400)
        self.assertEqual(self.client.post(self.base + '/import',
                         data={'archive': (BytesIO(content), 'x.zip'), 'extra': 'no'}).status_code, 400)
        duplicated = MultiDict([('archive', (BytesIO(content), 'x.zip')),
                                ('archive', (BytesIO(content), 'y.zip'))])
        self.assertEqual(self.client.post(self.base + '/import', data=duplicated).status_code, 400)
        self.assertEqual(self.upload(b'x' * (MAX_ARCHIVE_BYTES + 1)).status_code, 413)
        self.assertEqual(self.upload(b'not ZIP').status_code, 400)
        self.assertEqual(self.runtime.config.get_all(), before)
        self.assertFalse((self.runtime.paths.root / 'appearance-assets').exists())


if __name__ == '__main__':
    unittest.main()
