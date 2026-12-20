"""Current SDK contracts and dependency boundaries after removing import aliases."""
import unittest

from scriptneko import sdk
from tools.check_architecture import violations


class CompatibilityTests(unittest.TestCase):
    def test_current_api2_uses_only_canonical_project_identity(self):
        request = sdk.TranslationRequest(system='system', user='one::N::Hello', project_id='a'*32,
                                         file_key='a.json', batch_id='batch')
        response = sdk.TranslationResponse('one::Cześć', 7)
        error = sdk.PluginError('Safe failure', True)
        self.assertIsInstance(request, sdk.TranslationRequest)
        self.assertIsInstance(response, sdk.TranslationResponse)
        self.assertEqual((request.source_locale, request.target_locale), ('en', 'pl'))
        self.assertTrue(error.retryable)
        self.assertEqual(sdk.API_VERSION,2)
        self.assertEqual(request.project_id,'a'*32)
        self.assertFalse(hasattr(request,'project'))
        with self.assertRaises(TypeError):
            sdk.TranslationRequest(system='',user='',project='Demo',file_key='',batch_id='')

    def test_checker_rejects_private_sdk_and_lookalike_module_imports(self):
        for source in ('from scriptneko.sdk._scope import current',
                       'from scriptneko.sdk.contracts import _invoke',
                       'from scriptneko.sdk import _scope',
                       'from scriptneko.sdk import contracts',
                       'from scriptneko.sdk import services as private',
                       'from scriptneko.sdk import manifest',
                       'import scriptneko.sdk_fake',
                       'from scriptneko import runtime',
                       'import scriptneko',
                       'from plugin_api import TranslationRequest'):
            with self.subTest(source=source):
                self.assertTrue(violations('plugins/fixture/plugin.py', source))

    def test_checker_accepts_public_sdk_and_relative_plugin_helpers(self):
        for source in ('from scriptneko.sdk import TranslationRequest',
                       'from scriptneko import sdk',
                       'from scriptneko.sdk import testing, local_device',
                       'import scriptneko.sdk as sdk',
                       'from scriptneko.sdk.testing import exercise',
                       'from scriptneko.sdk.local_device import LocalDeviceClient',
                       'from .config import defaults'):
            with self.subTest(source=source):
                self.assertEqual(violations('examples/plugins/fixture/plugin.py', source), [])

    def test_removed_imports_are_rejected_even_in_composition_and_tests(self):
        for path in ('plugin_manager.py', 'src/scriptneko/bootstrap/factory.py',
                     'tools/check_plugins.py', 'tests/test_extension.py'):
            for module in ('template_manager', 'db_mysql', 'plugin_api', 'public_tunnel', 'translator', 'translation_service',
                           'msg_parser', 'scriptneko.adapters.msg_compat'):
                with self.subTest(path=path, module=module):
                    self.assertTrue(violations(path, f'import {module}'))
                    self.assertTrue(violations(path, f'from {module} import helper'))
        self.assertEqual(violations('plugin_manager.py', 'from scriptneko.sdk.contracts import _invoke'), [])

    def test_removed_nested_adapter_and_renderer_alias_do_not_bypass_import_checks(self):
        for source in ('from scriptneko.adapters import msg_compat',
                       'from native_overlay import NativeOverlay'):
            self.assertTrue(violations('tests/test_consumer.py', source))
        self.assertEqual(violations('native_overlay.py', 'from scriptneko.desktop.launcher import main'), [])
        self.assertEqual(violations('tests/test_consumer.py', 'from scriptneko.desktop.renderer import NativeOverlay'), [])


if __name__ == '__main__':
    unittest.main()
