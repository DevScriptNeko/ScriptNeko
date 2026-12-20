"""Validated, administrator-owned identity of the remote MCP resource server."""
import ipaddress
import re
from urllib.parse import urlsplit

from .projects import ProjectError

DEFAULT_MCP = {
    'enabled': False, 'public_url': '',
    'allowed_redirect_uris': ['https://chatgpt.com/connector_platform_oauth_redirect'],
    'allowed_client_metadata_urls': ['https://chatgpt.com/oauth/client.json'],
}


def public_https(value, *, origin=False):
    if (not isinstance(value, str) or not value.isascii() or len(value) > 2048
            or any(ord(c) <= 32 or ord(c) == 127 for c in value) or '\\' in value):
        raise ProjectError('invalid', 'Expected a public HTTPS URL')
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError as error:
        raise ProjectError('invalid', 'Invalid HTTPS URL') from error
    if (url.scheme != 'https' or not host or url.username is not None
            or url.password is not None or url.fragment or '%' in url.netloc
            or host.endswith('.') or port == 443 or (port is not None and not 1 <= port <= 65535)):
        raise ProjectError('invalid', 'Expected a canonical HTTPS URL')
    authority = '[' + host + ']' if ':' in host else host
    if port is not None:
        authority += ':' + str(port)
    if url.netloc != authority:
        raise ProjectError('invalid', 'Expected a canonical HTTPS authority')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if ('.' not in host or host.endswith(('.localhost', '.local'))
                or not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?', host)
                or any(not label or len(label) > 63 or label.startswith('-') or label.endswith('-') for label in host.split('.'))):
            raise ProjectError('invalid', 'Expected a public hostname')
    else:
        if not address.is_global:
            raise ProjectError('invalid', 'Private addresses cannot identify the public MCP server')
    if origin and (url.path or url.query):
        raise ProjectError('invalid', 'MCP public URL must be an HTTPS origin without a path')
    return value


def validate_mcp(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULT_MCP) or type(value['enabled']) is not bool:
        raise ProjectError('invalid', 'Invalid MCP configuration')
    if value['public_url'] or value['enabled']:
        public_https(value['public_url'], origin=True)
    for name in ('allowed_redirect_uris', 'allowed_client_metadata_urls'):
        items = value[name]
        if (not isinstance(items, list) or not 1 <= len(items) <= 20
                or any(not isinstance(item, str) for item in items) or len(set(items)) != len(items)):
            raise ProjectError('invalid', 'Expected 1–20 distinct URLs in ' + name)
        for item in items:
            public_https(item)
