"""CIMD downloader tested entirely with local mock sockets/responses."""

import io
import json
import unittest
from unittest.mock import Mock, patch
from scriptneko.adapters.http.mcp_client_metadata import ClientMetadataFetcher, ClientMetadataUnavailable, unique_object


class ClientMetadataTests(unittest.TestCase):
    def test_url_validation_and_private_mixed_dns_are_rejected_before_connection(self):
        fetcher = ClientMetadataFetcher()
        with patch('socket.create_connection') as connect, patch('socket.getaddrinfo', return_value=[
                (2, 1, 6, '', ('127.0.0.1', 443))]):
            for url in ('http://chatgpt.com/oauth/client.json', 'https://user@chatgpt.com/client.json',
                        'https://chatgpt.com/client.json#fragment', 'https://chatgpt.com/client.json'):
                with self.subTest(url=url), self.assertRaises(ClientMetadataUnavailable): fetcher(url)
            connect.assert_not_called()
        with patch('socket.create_connection') as connect, patch('socket.getaddrinfo', return_value=[
                (2, 1, 6, '', ('104.18.32.7', 443)), (2, 1, 6, '', ('169.254.169.254', 443))]):
            with self.assertRaises(ClientMetadataUnavailable): fetcher('https://chatgpt.com/oauth/client.json')
            connect.assert_not_called()

    def fixture_fetch(self, body, *, status=200, encoding='identity', mime='application/json', length=None):
        response = Mock()
        response.status = status
        response.getheader.side_effect = lambda key, default=None: {
            'Content-Encoding': encoding, 'Content-Type': mime, 'Content-Length': length,
        }.get(key, default)
        response.read.side_effect = io.BytesIO(body).read
        connection = Mock()
        connection.getresponse.return_value = response
        context = Mock()
        with patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('104.18.32.7', 443))]), \
             patch('socket.create_connection') as create, patch('ssl.create_default_context', return_value=context), \
             patch('http.client.HTTPSConnection', return_value=connection):
            result = ClientMetadataFetcher()('https://chatgpt.com/oauth/client.json')
        self.assertEqual(create.call_args.args[0], ('104.18.32.7', 443))
        self.assertEqual(context.wrap_socket.call_args.kwargs['server_hostname'], 'chatgpt.com')
        connection.request.assert_called_once_with('GET', '/oauth/client.json',
            headers={'Accept': 'application/json', 'Accept-Encoding': 'identity'})
        connection.close.assert_called_once()
        return result

    def test_exact_pinned_peer_tls_hostname_identity_and_no_environment_proxy(self):
        with patch.dict('os.environ', {'HTTPS_PROXY': 'http://evil.test:8080'}):
            self.assertEqual(self.fixture_fetch(b'{"client_id":"approved"}'), {'client_id': 'approved'})

    def test_redirect_compression_oversize_and_malformed_json_are_rejected(self):
        for body, options in (
            (b'{}', {'status': 302}), (b'{}', {'encoding': 'gzip'}), (b'{}', {'mime': 'text/html'}),
            (b'{}', {'length': '65537'}), (b'{}', {'length': 'bad'}),
            (b'a' * 65537, {}), (b'{"client_id":"one","client_id":"two"}', {}),
            (b'[]', {}), (b'null', {}), (b'not-json', {}),
        ):
            with self.subTest(options=options, size=len(body)), self.assertRaises(ClientMetadataUnavailable):
                self.fixture_fetch(body, **options)

    def test_duplicate_json_members_are_not_last_wins(self):
        with self.assertRaises(ValueError): unique_object([('client_id', 'one'), ('client_id', 'two')])
