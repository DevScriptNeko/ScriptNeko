"""Native reconstruction packages must refuse a host lacking their guards."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from tests.profile_paths import plugin_path
from scriptneko import sdk
from scriptneko.adapters.plugin_packages import inspect_archive
from scriptneko.services.projects import ProjectError
from scriptneko.game_assets.profile_bundle import ProfileBundleError, read_profile_bundle


def package():
    manifest = {
        'id': 'owned_integrity_floor', 'name': 'Owned integrity floor fixture',
        'version': '1.0.0', 'api_version': 2, 'min_sdk': '2.25.1',
        'entrypoint': 'plugin.py', 'enabled_by_default': False,
        'capabilities': ['formats'], 'formats': ['owned_integrity_floor:source'],
    }
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        archive.writestr('plugin.json', json.dumps(manifest))
        archive.writestr('plugin.py', 'raise AssertionError("Inspection must not import plugins")\n')
    return output.getvalue()


def test_unguarded_host_rejects_package_before_install_or_import():
    with TemporaryDirectory() as folder, patch('scriptneko.sdk.SDK_VERSION', '2.25.0'):
        with pytest.raises(ProjectError):
            inspect_archive(package(), Path(folder))


def test_guarded_host_admits_same_api_package_without_importing_it():
    with TemporaryDirectory() as folder, patch('scriptneko.sdk.SDK_VERSION', '2.25.1'):
        assert inspect_archive(package(), Path(folder))['min_sdk'] == '2.25.1'


def test_python_and_browser_patch_versions_agree_without_api_change():
    root = Path(__file__).resolve().parents[1]
    assert sdk.SDK_VERSION == '2.27.0'
    assert 'sdkVersion: "2.27.0"' in (root/'static/plugin-host.js').read_text(encoding='utf8')
    assert (sdk.API_VERSION, sdk.GAME_ASSET_API_VERSION, sdk.PACKAGE_CODEC_API_VERSION) == (2, 1, 2)


@pytest.mark.parametrize(('folder', 'required', 'old_host'), (
    ('profile_hakuoki_kyoto_winds', '2.25.1', '2.25.0'),
    ('profile_hakuoki_edo_blossoms', '2.25.1', '2.25.0'),
    ('profile_ephemeral_hunex', '2.25.1', '2.25.0'),
    ('profile_red_strings_linked', '2.25.1', '2.25.0'),
    ('profile_wee1_hd_graphics', '2.26.1', '2.26.0'),
    ('profile_wee2_hd_graphics', '2.26.1', '2.26.0'),
))
def test_native_profile_cannot_underdeclare_the_required_reconstruction_host(folder, required, old_host):
    root = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', folder)
    manifest = json.loads((root/'plugin.json').read_bytes())
    assert manifest['min_sdk'] == required
    assert read_profile_bundle(root, manifest)
    downgraded = dict(manifest, min_sdk=old_host)
    with pytest.raises(ProfileBundleError) as error:
        read_profile_bundle(root, downgraded)
    assert error.value.code == 'profile_bundle_sdk'
    assert read_profile_bundle(root, manifest)  # Parsed-profile cache never caches floor approval.
