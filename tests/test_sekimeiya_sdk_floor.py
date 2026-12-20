"""Large RPYC packages require the host's original-based integrity checks."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from tests.profile_paths import plugin_path
from scriptneko.adapters.plugin_packages import inspect_archive
from scriptneko.services.projects import ProjectError


class SekimeiyaSdkFloorTests(TestCase):
    def test_old_host_refuses_engine_and_profile_packages(self):
        root = Path(__file__).resolve().parents[1] / 'plugins'
        for name in ('vn_renpy_container', 'profile_sekimeiya_tips'):
            payload = BytesIO()
            with ZipFile(payload, 'w', compression=ZIP_DEFLATED) as archive:
                folder = plugin_path(root, name)
                for path in sorted(folder.rglob('*')):
                    if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                        archive.writestr(path.relative_to(folder).as_posix(), path.read_bytes())
            for sdk in ('2.24.0', '2.25.0'):
                with self.subTest(plugin=name, sdk=sdk), TemporaryDirectory() as temp:
                    with patch('scriptneko.sdk.SDK_VERSION', sdk), self.assertRaises(ProjectError):
                        inspect_archive(payload.getvalue(), Path(temp))
            with self.subTest(plugin=name, sdk='2.25.1'), TemporaryDirectory() as temp:
                with patch('scriptneko.sdk.SDK_VERSION', '2.25.1'):
                    manifest = inspect_archive(payload.getvalue(), Path(temp))
                self.assertEqual(manifest['min_sdk'], '2.25.1')
