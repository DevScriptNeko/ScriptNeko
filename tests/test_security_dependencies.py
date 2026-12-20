"""Never read a Windows device: verify the rejection before filesystem access."""
from importlib.metadata import version
import ntpath
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from werkzeug.security import safe_join


class DependencySecurityTests(unittest.TestCase):
    def test_windows_device_ads_names_are_rejected_before_any_open(self):
        # Exercise the Windows branch on every test platform. Replace only this
        # module's os reference: no global os.name changes or device file reads.
        windows = SimpleNamespace(name='nt', path=ntpath)
        with patch('werkzeug.security.os', windows):
            for name in ('NUL:', 'nul:stream', 'CON:', 'AUX:', 'PRN:', 'COM1:', 'LPT1:',
                         'folder/NUL:', 'folder/COM\u00b9.txt:stream'):
                with self.subTest(name=name):
                    self.assertIsNone(safe_join('static', name))
            self.assertEqual(safe_join('static', 'api-client.js'), 'static/api-client.js')

    def test_runtime_uses_fixed_werkzeug(self):
        major, minor, patch = map(int, version('werkzeug').split('.')[:3])
        self.assertGreaterEqual((major, minor, patch), (3, 1, 9))

    def test_runtime_uses_the_supported_security_patch_release(self):
        self.assertEqual(sys.version_info[:2], (3, 14))
        self.assertGreaterEqual(sys.version_info[:3], (3, 14, 8))
