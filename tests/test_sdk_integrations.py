"""No real binary, tunnel, webhook or game is used by these contracts."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, MagicMock, patch

from plugins.cloudflare_quick_tunnel import tunnel
from plugins.discord import plugin as discord
from scriptneko.sdk import PluginContext, PluginError
from scriptneko.sdk.local_device import LocalDeviceClient, luna_source


class IntegrationTests(unittest.TestCase):
    def test_pinned_download_verified_before_publication_and_cache_rechecked(self):
        good = b'synthetic binary, never executable'
        lock = {'assets': {'cloudflared-windows-amd64.exe': {'url': 'https://example.invalid/version/fixture', 'sha256': sha256(good).hexdigest()}}}
        with tempfile.TemporaryDirectory() as directory, patch.object(tunnel, '_platform_key', return_value=('windows', 'amd64')), patch.object(tunnel, 'BINARY_LOCK', lock):
            manager = tunnel.TunnelManager(directory)
            response = MagicMock()
            response.__enter__.return_value = response
            response.iter_content.return_value = [b'wrong hash']
            with patch.object(tunnel.requests, 'get', return_value=response) as get:
                with self.assertRaisesRegex(RuntimeError, 'integrity'):
                    manager._ensure_binary()
                self.assertFalse((Path(directory) / 'cloudflared.exe').exists())
                self.assertFalse((Path(directory) / 'cloudflared.exe.download').exists())
                response.iter_content.return_value = [good]
                path = Path(manager._ensure_binary())
                self.assertEqual(path.read_bytes(), good)
                self.assertEqual(manager._ensure_binary(), str(path))
                self.assertEqual(get.call_count, 2)
                path.write_bytes(b'modified cache')
                with self.assertRaisesRegex(RuntimeError, 'integrity'):
                    manager._ensure_binary()
                self.assertEqual(get.call_count, 2)
        for value in tunnel.BINARY_LOCK['assets'].values():
            self.assertNotIn('/latest/', value['url'])
            self.assertEqual(len(value['sha256']), 64)

    def test_discord_deduplicates_success_and_retries_unacknowledged_delivery(self):
        state = {}
        storage = Mock()
        storage.read.side_effect = lambda: dict(state)
        storage.update.side_effect = lambda transform: state.update(transform(dict(state)))
        context = PluginContext('discord', host=Mock(storage=storage))
        discord.setup(context)
        event = {'event_id': 'synthetic-event', 'entry_id': 1, 'revision': 2, 'text': 'PRIVATE TRANSLATION'}
        settings = {'webhook_url': 'https://discord.com/api/webhooks/123/synthetic'}
        callback = context.hooks['editor.after_save'][0]
        response = MagicMock(status_code=500)
        response.__enter__.return_value = response
        with patch.object(discord.requests, 'post', return_value=response) as post:
            with self.assertRaises(PluginError):
                callback(event, settings)
            self.assertEqual(state, {})
            response.status_code = 204
            callback(event, settings)
            callback(event, settings)
            self.assertEqual(post.call_count, 2)
            self.assertNotIn('PRIVATE TRANSLATION', json.dumps(post.call_args.kwargs['json']))
            self.assertEqual(post.call_args.kwargs['json']['allowed_mentions'], {'parse': []})

    def test_local_client_rejects_remote_target_and_embedded_client_compiles(self):
        for base in ('https://example.com:443', 'http://localhost:123', 'http://127.0.0.1:123/redirect', 'http://user@127.0.0.1:123'):
            with self.assertRaises(ValueError):
                LocalDeviceClient(base, 'b' * 32, 'synthetic')
        source = luna_source('http://127.0.0.1:22222', 'b' * 32, 'synthetic')
        namespace = {}
        exec(compile(source, 'selfbuild.py', 'exec'), namespace)
        self.assertIsInstance(namespace['TS']().langmap(), dict)
        self.assertNotIn('selfbuild_debug.log', source)
        self.assertNotIn('traceback', source)

    def test_local_client_uses_bearer_no_proxy_no_redirect_and_safe_fallback(self):
        client = LocalDeviceClient('http://127.0.0.1:22222', 'b' * 32, 'synthetic')
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        response.read.side_effect = [json.dumps(dict(success=True, api_version=2, actor_id=1,
            server_id='a'*32, project_id='b'*32)).encode(),
            b'{"success":true,"result":"Translated","match":"exact","similarity":1}']
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.return_value = response
            self.assertEqual(client.translate('Hello'), 'Translated')
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header('Authorization'), 'Bearer synthetic')
            self.assertNotIn('synthetic', request.full_url)
            self.assertNotIn('Hello', request.full_url)
            self.assertEqual(request.get_method(), 'POST')
            self.assertEqual(json.loads(request.data), {'text': 'Hello'})
            self.assertEqual(build.call_args.args[0].proxies, {})
            self.assertIsNone(build.call_args.args[1].redirect_request())
            build.return_value.open.side_effect = OSError('private transport detail')
            self.assertEqual(client.translate('Hello'), 'Hello')

    def test_luna_embedded_codec_fallback_only_when_idna_is_missing(self):
        import codecs
        source = luna_source('http://127.0.0.1:22222', 'b' * 32, 'synthetic')
        with patch.object(codecs, 'register') as register:
            exec(compile(source, 'selfbuild.py', 'exec'), {})
            register.assert_not_called()
        original = codecs.lookup
        def missing(name):
            if name == 'idna':
                raise LookupError('synthetic embedded interpreter')
            return original(name)
        with patch.object(codecs, 'lookup', side_effect=missing), patch.object(codecs, 'register') as register:
            exec(compile(source, 'selfbuild.py', 'exec'), {})
            register.assert_called_once()
            self.assertEqual(register.call_args.args[0]('idna').name, 'ascii')
            self.assertIsNone(register.call_args.args[0]('unrelated-codec'))
