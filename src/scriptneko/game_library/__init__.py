"""Local installed-game discovery; imports and HTTP policy live elsewhere.

Store metadata identifies candidates, never proves an engine/build or grants
filesystem access to a remote caller. Callers must enforce their local-device
boundary, and verify recipe fingerprints before importing selected sources.
"""
from collections import Counter
import os
from types import MappingProxyType

from .epic import EpicProvider
from .gog import GogProvider
from .metadata import READ_ERRORS
from .models import Diagnostic, DiscoveryResult, Installation, ManifestEvidence, Sources
from .registry import WindowsRegistry
from .steam import SteamProvider

__all__ = ['discover', 'Installation', 'ManifestEvidence', 'DiscoveryResult', 'Diagnostic',
           'Sources', 'SteamProvider', 'GogProvider', 'EpicProvider', 'WindowsRegistry']


def discover(*, providers=None, registry=None, environ=None):
    if providers is None and registry is None and os.name != 'nt':
        return DiscoveryResult(diagnostics=tuple(Diagnostic(store, 'platform_unavailable') for store in ('steam', 'gog', 'epic')))
    supplied_env = os.environ if environ is None else environ
    # No tokens, proxies, credentials or other account environment variables
    # are copied into this subsystem or exposed to its diagnostic records.
    local_env = {key: supplied_env[key] for key in ('ProgramData', 'PROGRAMDATA') if key in supplied_env}
    sources = Sources(registry or WindowsRegistry(), MappingProxyType(local_env))
    active = (SteamProvider(), GogProvider(), EpicProvider()) if providers is None else tuple(providers)
    if len(active) > 32:
        raise ValueError('provider_count_limit')
    installations, counts = {}, Counter()
    for provider in active:
        store = getattr(provider, 'store', 'unknown')
        store = store if store in {'steam', 'gog', 'epic'} else 'unknown'
        try:
            result = provider.discover(sources)
        except READ_ERRORS:
            counts[(store, 'provider_unavailable')] += 1
            continue
        for diagnostic in result.diagnostics:
            counts[(diagnostic.store, diagnostic.code)] += diagnostic.count
        for item in result.installations:
            key = (item.store, item.store_id, str(item.root).casefold())
            if key not in installations:
                installations[key] = item
            else:
                counts[(item.store, 'duplicate_installation')] += 1
    return DiscoveryResult(tuple(sorted(installations.values(), key=lambda item: (item.name.casefold(), item.store, item.store_id, str(item.root)))),
                           tuple(Diagnostic(store, code, count) for (store, code), count in sorted(counts.items())))
