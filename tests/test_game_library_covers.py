"""Local artwork fixtures and authenticated thumbnail boundary; no game assets."""
import base64
from dataclasses import replace
from hashlib import md5, sha256
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import test_plugin_app as host
from test_game_library_discovery import Fixtures
from scriptneko.game_library import EpicProvider, GogProvider, SteamProvider
from scriptneko.game_library.covers import MAX_COVER_BYTES, epic_covers, gog_covers, steam_covers
from scriptneko.game_library.models import CoverSource, Installation, Sources
from scriptneko.services.projects import ProjectError


def artwork(format='PNG', size=(80, 120)):
    with BytesIO() as stream:
        with Image.new('RGB', size, '#7c53ae') as image:
            image.save(stream, format)
        return stream.getvalue()


def put(root, name, data):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class LocalCoverDiscoveryTests(Fixtures):
    def test_steam_current_hashed_secondary_library_and_legacy_covers_are_optional(self):
        secondary = self.steam('Secondary')
        client = self.steam(index={'1': {'path': str(secondary)}})
        self.app(secondary)
        cache = client / 'appcache/librarycache'
        portrait = '101/' + 'a' * 40 + '/library_600x900.jpg'
        put(cache, portrait, artwork('JPEG'))
        put(cache, '101/' + 'b' * 40 + '/library_header.jpg', artwork('JPEG'))
        put(cache, '101_header.jpg', artwork('JPEG'))
        install = SteamProvider([client]).discover(self.sources).installations[0]
        self.assertEqual(install.covers[0].relative, portrait)
        self.assertEqual(len(install.covers), 3)
        evidence = install.manifest_evidence
        for source in install.covers:
            (source.root / source.relative).unlink()
        again = SteamProvider([client]).discover(self.sources).installations[0]
        self.assertEqual(again.covers, ())
        self.assertEqual(evidence, again.manifest_evidence)
        self.assertEqual(steam_covers([client], '../101'), ())

    def test_gog_matches_only_product_art_not_browser_or_other_products(self):
        self.gog()
        base = self.root / 'ProgramData'
        cache = base / 'GOG.com/Galaxy/webcache'
        name = '98765/gog/1234/' + 'c' * 64 + '_glx_vertical_cover.webp'
        put(cache, name, artwork('WEBP'))
        put(cache, '98765/gog/9999/' + 'd' * 64 + '_glx_vertical_cover.webp', artwork('WEBP'))
        put(cache, 'common/Cookies', b'not an artwork source')
        sources = Sources(self.registry, {'ProgramData': str(base)})
        installed = GogProvider().discover(sources).installations[0]
        self.assertEqual([x.relative for x in installed.covers], [name])
        self.assertEqual(gog_covers(sources, '9998'), ())
        self.assertEqual(gog_covers(self.sources, '1234'), ())
        self.assertEqual(gog_covers(sources, '../1234'), ())

    def test_epic_exact_catalog_hash_and_missing_or_unmapped_cache_fallback(self):
        base = self.epic()
        self.epic_item(base, CatalogNamespace='fixture', CatalogItemId='1234')
        raw = artwork('JPEG')
        digest = md5(raw, usedforsecurity=False).hexdigest()
        catalog = [{'id': '1234', 'namespace': 'fixture', 'keyImages': [
            {'type': 'DieselGameBoxTall', 'md5': digest, 'url': 'https://invalid.example/never-fetch.jpg'}]}]
        put(base, 'Epic/EpicGamesLauncher/Data/Catalog/catcache.bin', base64.b64encode(json.dumps(catalog).encode()))
        cache = base / 'Epic/EpicGamesLauncher/Data/ContentCache'
        unrelated = put(cache, 'b' * 32 + '.jpg', artwork('JPEG', (120, 80)))
        sources = Sources(self.registry, {'ProgramData': str(base)})
        self.assertEqual(EpicProvider().discover(sources).installations[0].covers, ())
        cover = put(cache, 'a' * 32 + '.jpg', raw)
        result = EpicProvider().discover(sources).installations[0]
        self.assertEqual(len(result.covers), 1)
        self.assertEqual(result.covers[0].relative, cover.name)
        self.assertEqual(result.covers[0].sha256, sha256(raw).hexdigest())
        self.assertNotIn(unrelated.name, str(result.covers))
        self.assertEqual(epic_covers(base, [('wrong-product', '1234')]), {})
        cover.unlink()
        self.assertEqual(EpicProvider().discover(sources).installations[0].covers, ())
        put(base, 'Epic/EpicGamesLauncher/Data/Catalog/catcache.bin', b'broken base64!')
        self.assertEqual(EpicProvider().discover(sources).installations[0].covers, ())

    def test_symlink_or_reparse_cache_never_becomes_a_cover(self):
        client = self.steam()
        outside = self.root / 'outside'
        put(outside, 'library_600x900.jpg', artwork('JPEG'))
        cache = client / 'appcache/librarycache'
        cache.mkdir(parents=True)
        self.link(outside, cache / '101')
        self.assertEqual(steam_covers([client], '101'), ())


class LocalCoverHttpTests(host.AppTestCase):
    BASE = '/api/v1/local-game-library'

    def setUp(self):
        self.runtime = host.application._get_current_object()
        self.client = self.runtime.app.test_client()
        host.authenticate(self.client)
        self.cache = self.runtime.paths.root / 'launcher-cover-fixture'
        self.cache.mkdir()
        self.cover_file = put(self.cache, 'cover.png', artwork())
        self.installation = Installation('steam', '1234', 'Fixture game', self.cache,
                                         covers=(CoverSource(self.cache, 'cover.png'),))
        self.library = self.runtime.game_library
        self.library.discover = lambda: SimpleNamespace(installations=(self.installation,), diagnostics=())

    def scan(self):
        result = self.client.post(self.BASE + '/scan', json={})
        self.assertEqual(result.status_code, 200, result.json)
        item = result.json['items'][0]
        self.assertNotIn(str(self.cache), json.dumps(result.json))
        self.identity = item['installation_id']
        self.url = self.BASE + '/installations/' + self.identity + '/cover'
        return item

    def test_thumbnail_is_metadata_free_bounded_webp_and_deduplicated(self):
        with BytesIO() as stream:
            with Image.new('RGB', (900, 1200), '#7c53ae') as image:
                exif = Image.Exif()
                exif[270] = 'Private camera metadata fixture'
                image.save(stream, 'JPEG', exif=exif)
            raw = stream.getvalue()
        self.cover_file.write_bytes(raw)
        self.assertTrue(self.scan()['cover_available'])
        with patch.object(self.runtime.image_derivatives, '_render', wraps=self.runtime.image_derivatives._render) as render:
            result = self.client.get(self.url)
            second = self.client.get(self.url)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.mimetype, 'image/webp')
        self.assertEqual(result.headers['Cache-Control'], 'private,no-store')
        self.assertEqual(result.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(result.data, second.data)
        self.assertEqual(render.call_count, 1)
        self.assertEqual(result.get_etag()[0], sha256(result.data).hexdigest())
        with Image.open(BytesIO(result.data)) as image:
            self.assertEqual(image.size, (480, 640))
            self.assertFalse(image.getexif())
            self.assertNotIn('icc_profile', image.info)
        self.assertEqual(self.cover_file.read_bytes(), raw)

    def test_absent_corrupt_gif_oversized_and_sha_changed_are_generic_fallbacks(self):
        for data in (b'<svg onload="evil()"/>', artwork('GIF'), b'\x89PNG\r\n\x1a\ntruncated',
                     artwork('PNG', (8193, 1)), b'x' * (MAX_COVER_BYTES + 1)):
            with self.subTest(kind=data[:12]):
                self.cover_file.write_bytes(data)
                self.scan()
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn(str(self.cache), response.get_data(as_text=True))
        self.cover_file.write_bytes(artwork())
        self.installation = replace(self.installation, covers=(CoverSource(self.cache, 'cover.png', '0' * 64),))
        self.scan()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.installation = replace(self.installation, covers=())
        self.assertFalse(self.scan()['cover_available'])
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_owner_expiry_auth_locality_and_query_boundary_apply_before_image_read(self):
        self.scan()
        self.assertEqual(self.client.get(self.url + '?path=secret').status_code, 400)
        with patch('scriptneko.game_library.paths.open_readonly', side_effect=AssertionError('unauthorized image read')):
            self.library.installations[self.identity]['actor_id'] = 99
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.library.installations[self.identity]['actor_id'] = 1
            self.library.installations[self.identity]['expires'] = 0
            self.assertEqual(self.client.get(self.url).status_code, 404)
        self.scan()
        remote = self.client.get(self.url, environ_overrides={'REMOTE_ADDR': '192.0.2.1'})
        self.assertEqual(remote.status_code, 403)
        member = self.runtime.app.test_client()
        host.authenticate(member, admin=False)
        self.assertEqual(member.get(self.url).status_code, 403)
        self.assertIn(self.runtime.app.test_client().get(self.url).status_code, (401, 403))
        self.assertEqual(self.client.get(self.BASE + '/installations/not-a-token/cover').status_code, 404)

    def test_permission_revocation_during_decode_does_not_disclose(self):
        self.scan()
        authorize = self.library.authorize
        try:
            with patch.object(self.runtime.image_derivatives, 'thumbnail', side_effect=lambda *args: self.revoke()):
                self.assertEqual(self.client.get(self.url).status_code, 403)
        finally:
            self.library.authorize = authorize
    def test_linked_cover_parent_is_rejected_even_with_a_valid_owned_token(self):
        outside = self.runtime.paths.root / 'outside-image-directory'
        put(outside, 'cover.png', artwork())
        Fixtures.link(self, outside, self.cache / 'linked')
        self.installation = replace(self.installation, covers=(CoverSource(self.cache, 'linked/cover.png'),))
        self.scan()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def revoke(self):
        # The completed decoder result must be followed by a fresh access check.
        self.library.authorize = lambda actor: (_ for _ in ()).throw(ProjectError('forbidden', 'Access revoked'))
        return b'RIFFfakeWEBP', 'image/webp', '0' * 64
