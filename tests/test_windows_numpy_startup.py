"""The Windows PNG accelerator must load before the application starts threads."""
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scriptneko.bootstrap import factory


class WindowsNumpyStartupTests(unittest.TestCase):
    def setUp(self):
        self.env = {}
        self.system = SimpleNamespace(platform='win32', modules={})
        self.enterContext(patch.object(factory, 'sys', self.system))
        self.enterContext(patch.object(factory, 'os', SimpleNamespace(environ=self.env)))
        self.events = []
        self.enterContext(patch.object(factory, 'import_module', self.load))

    def load(self, name):
        self.events.append((name, threading.current_thread(), self.env.get('OPENBLAS_NUM_THREADS')))

    def test_cold_factory_preloads_on_main_thread_before_runtime_creation(self):
        class BeforeRuntime(Exception):
            pass

        def configure(*args, **kwargs):
            self.assertEqual(self.events, [('numpy', threading.main_thread(), '1')])
            self.assertEqual(self.env, {})
            raise BeforeRuntime

        with TemporaryDirectory() as root, patch('config.Config', side_effect=configure):
            with self.assertRaises(BeforeRuntime):
                factory.create_app(root, testing=True, environ={})

    def test_explicit_setting_survives_and_missing_acceleration_is_optional(self):
        for original in ({}, {'OPENBLAS_NUM_THREADS': '4'}):
            with self.subTest(original=original):
                self.env.update(original)

                def absent(name):
                    self.load(name)
                    raise ImportError('optional game-assets extra')

                with patch.object(factory, 'import_module', absent):
                    factory._preload_windows_numpy()
                self.assertEqual(self.events[-1], ('numpy', threading.main_thread(),
                                                   original.get('OPENBLAS_NUM_THREADS', '1')))
                self.assertEqual(self.env, original)

    def test_warm_or_non_windows_startup_and_embedded_worker_do_not_load_again(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(factory._preload_windows_numpy).result(timeout=5)
        self.system.platform = 'linux'
        factory._preload_windows_numpy()
        self.system.platform = 'win32'
        self.system.modules['numpy'] = object()
        factory._preload_windows_numpy()
        self.assertEqual(self.events, [])
        self.assertEqual(self.env, {})
