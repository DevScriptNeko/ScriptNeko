"""Native validation must cross the lazy adapter's read-only boundary."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from scriptneko.adapters.plugin_formats import PluginFormat
from scriptneko.sdk import FormatError, GameAssetError


class Manager:
    def __init__(self, callback):
        self.callback = callback
        self.invocations = []

    @contextmanager
    def operation(self, plugin_id, *, invocation):
        self.invocations.append((plugin_id, invocation))
        yield SimpleNamespace(formats={'owned:format': SimpleNamespace(
            validate_native_replacement=self.callback)})


def test_native_validation_is_readonly_and_cannot_mutate_callers_configuration():
    config = {'nested': ['owned']}

    def callback(candidate, canonical, received):
        assert (candidate, canonical) == (b'candidate', b'canonical')
        received['nested'].append('private mutation')

    manager = Manager(callback)
    adapter = PluginFormat(manager, 'owned', 'owned:format')
    assert adapter.validate_native_replacement(b'candidate', b'canonical', config) is None
    assert config == {'nested': ['owned']}
    plugin_id, invocation = manager.invocations[0]
    assert plugin_id == 'owned'
    assert invocation.readonly is True
    assert invocation.surface == 'format'


def test_native_validation_preserves_safe_codec_rejection():
    def callback(*args):
        raise GameAssetError('document_integrity', 'Owned rejection')

    adapter = PluginFormat(Manager(callback), 'owned', 'owned:format')
    with pytest.raises(FormatError) as error:
        adapter.validate_native_replacement(b'a', b'b', {})
    assert error.value.diagnostic.code == 'document_integrity'


def test_native_validation_rejects_async_callbacks():
    async def callback(*args):
        return None

    adapter = PluginFormat(Manager(callback), 'owned', 'owned:format')
    with pytest.raises(FormatError) as error:
        adapter.validate_native_replacement(b'a', b'b', {})
    assert error.value.diagnostic.code == 'plugin_format'
