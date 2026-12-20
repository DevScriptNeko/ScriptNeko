"""Real HTTP library/native pipeline using only tiny temporary synthetic games."""
from contextlib import contextmanager
from hashlib import sha256
from types import SimpleNamespace

import edit_preview
from test_game_asset_workspace import ArchiveCodec, ImageCodec, TextCodec, archive, png
from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource
from scriptneko.game_library.models import CoverSource

_application_fixture = edit_preview.application_fixture


@contextmanager
def application_fixture(**options):
    with _application_fixture(**options) as app:
        runtime = app.extensions['scriptneko']
        runtime.game_assets.register_archive_codec(ArchiveCodec())
        runtime.game_assets.register_image_codec(ImageCodec())
        runtime.templates.registry.register(TextCodec())
        inputs = {
            'scene.int': archive({'script.cst': b'[{"speaker":"Alice","text":"Synthetic hello","command":7}]', 'unknown.bin': b'keep'}),
            'image.int': archive({'hero.hg3': png('red'), 'unknown.bin': b'keep'}),
        }
        runtime.game_assets.register_game_profile(GameProfile('fixture:library', '1.0.0', 'Fixture library profile', 'Synthetic engine', 'Test edition', (
            GameSource('scene.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),), sha256(inputs['scene.int']).hexdigest()),
            GameSource('image.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.hg3', 'image', CodecRef('fixture:image', '1.0.0')),), sha256(inputs['image.int']).hexdigest()),
        )))
        installations = []
        for store, name in [('steam', 'Synthetic Steam game'), ('gog', 'Synthetic GOG game'), ('epic', 'Fixture library game')]:
            root = runtime.paths.root / 'synthetic-local-library' / store
            root.mkdir(parents=True)
            for key, content in inputs.items():
                (root / key).write_bytes(content)
            (root / 'Game.exe').write_bytes(b'MZ inert fixture, never read or executed')
            covers = ()
            if store != 'gog':
                cover_root = runtime.paths.root / 'synthetic-launcher-art' / store
                cover_root.mkdir(parents=True)
                (cover_root / 'cover.png').write_bytes(png('purple'))
                covers = (CoverSource(cover_root, 'cover.png'),)
            installations.append(SimpleNamespace(store=store, store_id='synthetic-' + store, name=name,
                                                  root=root, manifest_evidence={}, covers=covers))
        # Discovery is the only replacement. All capabilities, CSRF, metadata,
        # hashing, SSE, selection and import endpoints remain production code.
        runtime.game_library.discover = lambda: SimpleNamespace(installations=tuple(installations), diagnostics=())
        yield app


if __name__ == '__main__':
    edit_preview.application_fixture = application_fixture
    edit_preview.main()
