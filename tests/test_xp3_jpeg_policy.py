# SPDX-License-Identifier: GPL-3.0-only
"""Auto-detected archives never authorize unrelated native image drafts."""
from pathlib import Path
from types import SimpleNamespace

from scriptneko.adapters.native_preview_policy import qualified_auto_xp3_jpeg_pin
from scriptneko.game_assets.contracts import profile_to_dict
from scriptneko.vn_auto.scan import scan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers
from tests.test_xp3_ordinary_art import _raster


def test_preview_is_bound_to_the_actual_source_and_codec(tmp_path):
    root = Path(__file__).resolve().parents[1] / 'plugins/engines/vn_kirikiri'
    runtime = SimpleNamespace(
        plugins=SimpleNamespace(records={'vn_kirikiri': {'path': root}}, enabled=lambda _: True),
        game_assets=providers(('vn_kirikiri',))[0],
    )
    text = 'Hello[p]\n'.encode('utf-8-sig')
    (tmp_path / 'data.xp3').write_bytes(fixture([
        ('story.ks', [(1, text)]), ('album/x.JPG', [(0, _raster('JPEG'))]),
    ]))
    result = scan(tmp_path, providers, target_locale='pl')
    assert result.profile and result.images == 1
    profile = profile_to_dict(result.profile)
    workspace = SimpleNamespace(manifest={'profile': profile}, native_context=SimpleNamespace(source_locale='en'))
    jpeg = {'codec_id': 'vn_kirikiri:seven-days-jpeg-metadata', 'version': '1.0.0',
            'config': {'format': 'jpeg', 'variant': 'kag-native-jpeg-v1'}}
    pin = qualified_auto_xp3_jpeg_pin(runtime, workspace, jpeg)
    assert pin and len(pin) == 64
    for changed in (dict(jpeg, version='1.0.1'), dict(jpeg, codec_id='vn_kirikiri:jpeg'),
                    dict(jpeg, config={'format': 'jpeg', 'variant': 'marco-metadata-v1'}),
                    dict(jpeg, config={'format': 'jpeg'}), dict(jpeg, ignored=True)):
        assert qualified_auto_xp3_jpeg_pin(runtime, workspace, changed) is None
    for changed in (dict(profile, version='2.0.0'), dict(profile, engine='Unknown'),
                    dict(profile, source_locales=['ja']), dict(profile, profile_id='vn_auto:local-' + '0'*48),
                    dict(profile, sources=[dict(profile['sources'][0], sha256='0'*64)])):
        workspace.manifest['profile'] = changed
        assert qualified_auto_xp3_jpeg_pin(runtime, workspace, jpeg) is None
    workspace.manifest['profile'] = profile
    runtime.plugins.enabled = lambda _: False
    assert qualified_auto_xp3_jpeg_pin(runtime, workspace, jpeg) is None
