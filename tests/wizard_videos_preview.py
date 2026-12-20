"""An installed game with a synthetic playable video and no real game files."""
from base64 import b64decode
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import game_library_preview as fixture


@contextmanager
def video_fixture(**options):
    sample = b64decode((Path(__file__).parent / 'fixtures/wizard-vp8.webm.b64').read_bytes())
    with fixture.application_fixture(**options) as app:
        game = app.extensions['scriptneko'].game_library.discover().installations[0]
        game.store_id = '88321'
        (game.root / 'Intro.webm').write_bytes(sample)
        # A similarly named video must not be linked just because it exists.
        (game.root / 'Unrelated.webm').write_bytes(sample)
        catalog = {game.store_id: [dict(name='Intro.webm', size=len(sample), fingerprint=sha256(sample).hexdigest())]}
        with patch('scriptneko.adapters.game_library_content.movie_catalog', return_value=catalog):
            yield app


if __name__ == '__main__':
    fixture.edit_preview.application_fixture = video_fixture
    fixture.edit_preview.main()
