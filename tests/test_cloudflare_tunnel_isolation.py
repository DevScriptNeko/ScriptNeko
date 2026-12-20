"""Quick Tunnel configuration isolation; no binary, process or network calls."""
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from plugins.cloudflare_quick_tunnel import tunnel as implementation


class CloudflareTunnelIsolationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data_dir = Path(self.directory.name).resolve() / 'plugin-data'
        self.manager = implementation.TunnelManager(self.data_dir)
        self.addCleanup(self.manager.stop)

    def mocked_start(self, *, process=None, spawn_error=None, reader_error=None):
        stack = ExitStack()
        self.addCleanup(stack.close)
        process = process or Mock(stderr=[], wait=Mock(return_value=0))
        stack.enter_context(patch.object(self.manager, '_ensure_binary', return_value='offline-cloudflared'))
        popen = stack.enter_context(patch.object(implementation.subprocess, 'Popen',
                                               return_value=process, side_effect=spawn_error))
        thread = stack.enter_context(patch.object(implementation.threading, 'Thread'))
        thread.return_value.start.side_effect = reader_error
        return process, popen

    def private_config(self, popen):
        command = popen.call_args.args[0]
        self.assertEqual(command[:3], ['offline-cloudflared', 'tunnel', '--config'])
        self.assertEqual(command[4:6], ['--no-autoupdate', '--url'])
        path = Path(command[3])
        self.assertTrue(path.is_absolute())
        self.assertEqual(path.parent, self.data_dir.resolve())
        return path

    def test_private_empty_config_and_child_env_preserve_user_named_tunnel(self):
        user_config = Path(self.directory.name) / 'user-home' / '.cloudflared' / 'config.yml'
        user_config.parent.mkdir(parents=True)
        contents = 'ingress:\n  - service: http://other-service.invalid:4567\n'
        user_config.write_text(contents, encoding='utf-8')
        parent_env = {
            'HOME': str(user_config.parent.parent), 'PATH': 'unchanged-path',
            'SystemRoot': 'unchanged-system-root', 'HTTPS_PROXY': 'unchanged-proxy',
            'NO_PROXY': '127.0.0.1,localhost',
            'TUNNEL_URL': 'http://other-service.invalid:9999',
            'Tunnel_Name': 'unrelated-named-tunnel',
            'tunnel_http_host_header': 'other-service.invalid',
            'TUNNEL_TOKEN': 'unrelated-fixture-token',
            'TUNNEL_METRICS': '0.0.0.0:8765',
        }
        original_env = dict(parent_env)
        _, popen = self.mocked_start()
        with patch.object(implementation.os, 'environ', parent_env):
            self.assertEqual(self.manager.start(23456)['status'], 'starting')
        config_path = self.private_config(popen)
        self.assertEqual(config_path.read_bytes(), b'{}\n')
        self.assertEqual(popen.call_args.args[0][-1], 'http://127.0.0.1:23456')
        child_env = popen.call_args.kwargs['env']
        self.assertFalse(any(name.upper().startswith('TUNNEL_') for name in child_env))
        self.assertEqual(child_env, {key: value for key, value in parent_env.items()
                                     if not key.upper().startswith('TUNNEL_')})
        self.assertEqual(parent_env, original_env)
        self.assertEqual(user_config.read_text(encoding='utf-8'), contents)
        if os.name != 'nt':
            self.assertEqual(config_path.stat().st_mode & 0o077, 0)
        self.manager.stop()
        self.assertFalse(config_path.exists())
        self.assertEqual(user_config.read_text(encoding='utf-8'), contents)

    def test_repeated_start_reuses_process_and_restart_gets_fresh_private_config(self):
        process, popen = self.mocked_start()
        self.manager.start(23456)
        first = self.private_config(popen)
        self.assertEqual(self.manager.start(23456)['status'], 'starting')
        popen.assert_called_once()
        self.assertEqual(list(self.data_dir.glob('quick-tunnel-*.yml')), [first])
        self.assertEqual(self.manager.stop()['status'], 'stopped')
        self.assertFalse(first.exists())
        self.manager.start(23457)
        second = self.private_config(popen)
        self.assertNotEqual(first, second)
        self.assertEqual(second.read_bytes(), b'{}\n')
        self.assertEqual(popen.call_args.args[0][-1], 'http://127.0.0.1:23457')
        self.manager.stop()
        self.assertFalse(second.exists())
        self.assertEqual(process.terminate.call_count, 2)

    def test_spawn_failure_removes_only_owned_scratch_config(self):
        self.data_dir.mkdir()
        unrelated = self.data_dir / 'other-plugin-file.yml'
        unrelated.write_text('keep: true\n', encoding='utf-8')
        _, popen = self.mocked_start(spawn_error=OSError('offline spawn failure'))
        result = self.manager.start(23456)
        self.assertEqual(result['status'], 'error')
        config_path = self.private_config(popen)
        self.assertFalse(config_path.exists())
        self.assertIsNone(self.manager._proc)
        self.assertIsNone(self.manager._config_path)
        self.assertEqual(unrelated.read_text(encoding='utf-8'), 'keep: true\n')

    def test_unexpected_process_exit_cleans_its_private_config(self):
        process, popen = self.mocked_start(process=Mock(
            stderr=['Your URL: https://offline-fixture.trycloudflare.com\n'],
            wait=Mock(return_value=7)))
        self.manager.start(23456)
        config_path = self.private_config(popen)
        self.manager._read_output(process)
        self.assertEqual(self.manager.get_status(), {
            'status': 'error', 'url': None, 'error': 'cloudflared exited (code 7)',
        })
        self.assertIsNone(self.manager._proc)
        self.assertIsNone(self.manager._config_path)
        self.assertFalse(config_path.exists())

    def test_reader_of_old_process_cannot_remove_new_generation_config(self):
        first_process = Mock(stderr=[], wait=Mock(return_value=0))
        second_process = Mock(stderr=[], wait=Mock(return_value=0))
        _, popen = self.mocked_start(process=first_process)
        self.manager.start(23456)
        first = self.private_config(popen)
        self.manager.stop()
        popen.return_value = second_process
        self.manager.start(23456)
        second = self.private_config(popen)
        self.manager._read_output(first_process)
        self.assertFalse(first.exists())
        self.assertEqual(second.read_bytes(), b'{}\n')
        self.assertIs(self.manager._proc, second_process)
        self.assertEqual(self.manager.get_status()['status'], 'starting')

    def test_reader_start_failure_stops_process_and_removes_config(self):
        process, popen = self.mocked_start(reader_error=RuntimeError('offline reader failure'))
        self.assertEqual(self.manager.start(23456)['status'], 'error')
        process.terminate.assert_called_once()
        self.assertFalse(self.private_config(popen).exists())
        self.assertIsNone(self.manager._proc)
        self.assertIsNone(self.manager._config_path)

    def test_stop_timeout_kills_owned_process_and_cleans_config(self):
        process = Mock(stderr=[], wait=Mock(side_effect=[
            subprocess.TimeoutExpired('offline-cloudflared', 5), 0,
        ]))
        _, popen = self.mocked_start(process=process)
        self.manager.start(23456)
        config_path = self.private_config(popen)
        self.assertEqual(self.manager.stop()['status'], 'stopped')
        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        self.assertEqual(process.wait.call_count, 2)
        self.assertFalse(config_path.exists())

    def test_missing_plugin_data_directory_does_not_fallback_to_user_config(self):
        missing = implementation.TunnelManager()
        with patch.object(missing, '_ensure_binary', return_value='offline-cloudflared'), \
                patch.object(implementation.subprocess, 'Popen') as popen:
            result = missing.start(23456)
        self.assertEqual(result['status'], 'error')
        self.assertIn('Host plugin data directory required', result['error'])
        popen.assert_not_called()


if __name__ == '__main__':
    unittest.main()
