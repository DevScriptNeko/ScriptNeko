"""Appearance customization uses real authority, bounded rasters and receipts."""
from copy import deepcopy
from io import BytesIO
import os
from unittest.mock import patch
from uuid import uuid4
from werkzeug.datastructures import MultiDict

from PIL import Image

import test_plugin_app as fixture
from scriptneko.adapters.appearance_settings import CUSTOMIZATION
from scriptneko.services.appearance_customization import default_customization

BASE = '/api/v1/settings/appearance'


def picture(size=(2200, 1200)):
    with Image.new('RGB', size, '#8265ba') as image, BytesIO() as output:
        exif = Image.Exif()
        exif[270] = 'Private camera metadata'
        image.save(output, 'JPEG', exif=exif)
        return output.getvalue()


class AppearanceCustomizationTests(fixture.AppTestCase):
    def setUp(self):
        super().setUp()
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)

    def upload(self, content, **kwargs):
        return self.client.post(BASE + '/images', data={'image': (BytesIO(content), 'untrusted.jpg')}, **kwargs)

    def command(self, customization):
        return {'revision': self.client.get(BASE).json['revision'], 'operation_id': uuid4().hex,
                'values': {'template': 'neko', 'customization': customization}}

    def test_upload_sanitizes_bounds_deduplicates_and_public_read_cannot_escape(self):
        source = picture()
        first = self.upload(source)
        self.assertEqual(first.status_code, 200)
        self.assertEqual((first.json['width'], first.json['height']), (1920, 1047))
        second = self.upload(source)
        self.assertEqual(first.json['id'], second.json['id'])
        files = list((self.runtime.paths.root / 'appearance-assets').glob('*.jpg'))
        self.assertEqual(len(files), 1)
        public = self.runtime.app.test_client()
        response = public.get('/appearance/images/' + first.json['id'] + '.jpg')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'image/jpeg')
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        with Image.open(BytesIO(response.data)) as image:
            self.assertEqual(image.size, (1920, 1047))
            self.assertFalse(image.getexif())
        response.close()
        for identity in ('../config', 'a' * 64, 'bad'):
            self.assertEqual(public.get('/appearance/images/' + identity + '.jpg').status_code, 404)
        storage = self.runtime.paths.root / 'appearance-assets'
        # Keep the original file reachable inside the disposable installation.
        # Rejection must come from the link itself, even when containment holds.
        original = files[0].read_bytes()
        target = storage.rename(storage.with_name('appearance-originals'))
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(target), str(storage))
            self.addCleanup(storage.rmdir)
            self.assertTrue(storage.is_junction())
        else:
            storage.symlink_to(target, target_is_directory=True)
            self.addCleanup(storage.unlink)
            self.assertTrue(storage.is_symlink())
        self.assertTrue(files[0].samefile(target / files[0].name))
        with public.get('/appearance/images/' + first.json['id'] + '.jpg') as denied:
            self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.upload(source).status_code, 503)
        self.assertEqual(self.upload(picture((32, 32))).status_code, 503)
        self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, {files[0].name: original})

    def test_upload_checks_authority_csrf_origin_byte_and_pixel_budgets(self):
        member = self.runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        for client, status in ((member, 403), (self.runtime.app.test_client(), 401)):
            self.assertEqual(client.post(BASE + '/images', data={'image': (BytesIO(picture()), 'x.jpg')}).status_code, status)
        for headers in ({'X-CSRF-Token': ''}, {'Origin': 'https://outside.example'}):
            self.assertEqual(self.upload(picture(), headers=headers).status_code, 403)
        for content in (b'<svg onload="alert(1)"></svg>', b'not an image', b'\xff\xd8\xffdamaged'):
            self.assertEqual(self.upload(content).status_code, 400)
        duplicate = MultiDict([('image', (BytesIO(picture()), 'one.jpg')),
                               ('image', (BytesIO(picture()), 'two.jpg'))])
        self.assertEqual(self.client.post(BASE + '/images', data=duplicate).status_code, 400)
        self.assertEqual(self.upload(b'x' * (8 * 1024 * 1024 + 1)).status_code, 413)
        self.assertEqual(self.upload(picture((8193, 1))).status_code, 413)
        self.assertFalse((self.runtime.paths.root / 'appearance-assets').exists())

    def test_transparent_upload_serves_actual_png_mime_and_alpha_at_legacy_public_url(self):
        public = self.runtime.app.test_client()
        for format in ('PNG', 'WEBP'):
            with self.subTest(format=format), Image.new('RGBA', (4, 1)) as image, BytesIO() as output:
                pixels = [(20, 40, 60, 0), (80, 100, 120, 64),
                          (140, 160, 180, 128), (200, 220, 240, 255)]
                image.putdata(pixels)
                image.save(output, format, **({'lossless': True, 'exact': True} if format == 'WEBP' else {}))
                uploaded = self.upload(output.getvalue())
                self.assertEqual(uploaded.status_code, 200)
                response = public.get('/appearance/images/' + uploaded.json['id'] + '.jpg')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, 'image/png')
                self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
                with Image.open(BytesIO(response.data)) as served:
                    self.assertEqual(served.mode, 'RGBA')
                    self.assertEqual(list(served.get_flattened_data()), pixels)
                    self.assertFalse(served.info)
                response.close()

    def test_palette_image_save_replays_and_survives_reload_without_affecting_other_config(self):
        image = self.upload(picture((300, 120))).json['id']
        customization = default_customization()
        customization['images'] = {'sidebar': image, 'topbar': image}
        customization['palettes'] = {'light': {'primary': '#654321'}, 'dark': {'primary': '#abcdef', 'bg': '#112233'}}
        command = self.command(customization)
        stale = self.command(default_customization())
        self.runtime.config.update({'BATCH_SIZE': 17})
        receipt = self.client.post(BASE, json=command)
        self.assertEqual(receipt.status_code, 200)
        self.assertEqual(receipt.json['customization'], customization)
        replay = self.client.post(BASE, json=command)
        self.assertTrue(replay.json['replayed'])
        self.assertEqual(self.client.post(BASE, json=stale).status_code, 409)
        self.assertEqual(self.client.get(BASE).json['customization'], customization)
        self.assertEqual(self.runtime.config.get(CUSTOMIZATION), customization)
        self.assertEqual(self.runtime.config.get('BATCH_SIZE'), 17)
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('scriptneko-appearance-customization', html)
        self.assertIn(image, html)
        # Selecting a different theme is a partial settings update; the user's
        # independently saved customization is not silently discarded.
        snapshot = self.client.get(BASE).json
        self.assertEqual(self.client.post(BASE, json={'revision': snapshot['revision'], 'operation_id': uuid4().hex,
                         'values': {'template': 'neko'}}).status_code, 200)
        self.assertEqual(self.client.get(BASE).json['customization'], customization)

    def test_unsafe_css_remote_images_missing_rasters_and_failed_save_do_not_publish_config(self):
        customization = default_customization()
        invalid = []
        for token, value in (('background-image', 'url(https://outside.example)'), ('primary', 'red'), ('text', '#fff')):
            draft = deepcopy(customization)
            draft['palettes']['light'][token] = value
            invalid.append(draft)
        for image in ('https://outside.example/image.jpg', '../config.json', 'a' * 64):
            draft = deepcopy(customization)
            draft['images']['topbar'] = image
            invalid.append(draft)
        before = self.runtime.config.get_all()
        for value in invalid:
            self.assertEqual(self.client.post(BASE, json=self.command(value)).status_code, 400)
        self.assertEqual(self.runtime.config.get_all(), before)
        customization['palettes']['light']['primary'] = '#abcdef'
        command = self.command(customization)
        with patch.object(self.runtime.config, 'save', return_value=False):
            self.assertEqual(self.client.post(BASE, json=command).status_code, 503)
        self.assertEqual(self.runtime.config.get_all(), before)
        self.assertEqual(self.client.post(BASE, json=command).status_code, 200)
