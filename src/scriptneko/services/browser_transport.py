"""Shared transport rules for HTTP and realtime browser credentials.

The HTTP composition root establishes the scheme using explicitly trusted
proxy peers. Forwarding headers never establish direct local authority.
"""
import ipaddress
from urllib.parse import urlsplit

from .guest_entry import guest_grant_key


FORWARDED_HEADERS = (
    'CF-Connecting-IP', 'X-Forwarded-For', 'X-Real-IP', 'Forwarded',
    'X-Client-IP', 'X-Forwarded', 'Forwarded-For', 'X-Forwarded-Proto',
    'X-Forwarded-Host',
)


def direct_local(*, peer, host, headers):
    """Both the transport peer and requested host must identify loopback."""
    if any(headers.get(name) for name in FORWARDED_HEADERS):
        return False
    try:
        return (ipaddress.ip_address(peer).is_loopback
                and urlsplit(host).hostname in {'127.0.0.1', 'localhost', '::1'})
    except (ValueError, TypeError):
        return False


def protected_transport(*, secure, peer, host, headers):
    """TLS or direct loopback may exchange a password or browser capability."""
    return bool(secure or direct_local(peer=peer, host=host, headers=headers))


def has_private_authority(credentials):
    """Account sessions and per-project password/link grants need protection."""
    prefix = guest_grant_key('')
    return bool(credentials.get('user_id') or any(
        isinstance(key, str) and key.startswith(prefix) and value
        for key, value in credentials.items()
    ))
