# SPDX-License-Identifier: GPL-3.0-only
"""Local overlay launch contracts. No real helper or Luna process is started."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import test_plugin_app as fixture
from scriptneko.adapters import native_launcher
from scriptneko.services.edits import EditError

URL = '/api/v1/local-game-library/luna-overlay'


@contextmanager
def windows_launcher():
    # Keep path resolution and the test host OS unchanged in Linux CI.
    with patch.object(native_launcher, 'os', SimpleNamespace(name='nt')), \
         patch.object(subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True), \
         patch.object(subprocess, 'Popen') as launch:
        launch.return_value.poll.return_value = None
        yield launch


def test_local_authority_checked_before_decode_and_no_project_credentials():
    with fixture.application_fixture() as app, windows_launcher() as launch:
        app.config['SCRIPTNEKO_PROFILE'] = 'local'
        runtime = app.extensions['scriptneko']
        admin, member, anon = (app.test_client() for _ in range(3))
        fixture.authenticate(admin)
        fixture.authenticate(member, admin=False)
        command = {'language': 'pl'}
        for client, expected in ((anon, 401), (member, 403)):
            assert client.post(URL, data='not json').status_code == expected
        for headers in ({'X-CSRF-Token': ''}, {'X-CSRF-Token': 'invalid'},
                        {'Sec-Fetch-Site': 'cross-site'}, {'Origin': 'http://example.test'},
                        {'Forwarded': 'for=192.0.2.1'}, {'X-Forwarded-Host': 'localhost'}):
            assert admin.post(URL, headers=headers, json=command).status_code == 403
        assert admin.post(URL, json=command, base_url='https://localhost',
                          environ_overrides={'REMOTE_ADDR': '192.0.2.1'}).status_code == 403
        for profile in ('team', 'embedded', None):
            app.config['SCRIPTNEKO_PROFILE'] = profile
            assert admin.post(URL, json=command).status_code == 403
        app.config['SCRIPTNEKO_PROFILE'] = 'local'
        assert admin.post(URL + '?path=anything', json=command).status_code == 400
        for invalid in ({}, {'language': None}, {'language': True}, {'language': ['pl']},
                        {'language': 'zz-ZZ'}, {'language': '../en'}, {'language': '--start-hidden'},
                        command | {'project_id': 'a'*32}, command | {'port': 2333},
                        command | {'path': 'Luna.exe'}, command | {'token': 'stub'}):
            assert admin.post(URL, json=invalid).status_code == 400
        assert admin.post(URL, data='{"language":"pl"}', content_type='text/plain').status_code == 400
        assert admin.post(URL, json={'language': 'x' * 17000}).status_code == 413
        with patch.object(native_launcher, 'os', SimpleNamespace(name='posix')):
            assert admin.post(URL, json=command).status_code == 503
        launch.assert_not_called()
        with patch.dict(os.environ, {'SCRIPTNEKO_DEVICE_TOKEN': 'secret', 'PYTHONPATH': 'other',
                                    'SECRET_KEY': 'private', 'SAMPLE_API_KEY': 'key'}), \
             patch.object(runtime.device_credentials, 'issue', side_effect=AssertionError('Issued a credential')):
            response = admin.post(URL, json=command)
        assert response.status_code == 200 and response.json == {'success': True}
        args, kwargs = launch.call_args
        helper = runtime.native_launcher.helper
        assert helper.name == 'native_overlay.py'
        assert args == ([sys.executable, str(helper), '--luna', '--language', 'pl'],)
        assert kwargs['cwd'] == str(helper.parent)
        assert kwargs['close_fds'] and kwargs['creationflags'] == 0x08000000
        assert not kwargs.get('shell')
        assert kwargs['stdin'] == subprocess.PIPE
        env = kwargs['env']
        assert not ({'SCRIPTNEKO_DEVICE_TOKEN', 'SECRET_KEY', 'SAMPLE_API_KEY', 'PYTHONPATH'} & env.keys())
        assert env['SCRIPTNEKO_DATA_DIR'] == str(runtime.paths.root)
        assert env['SCRIPTNEKO_NATIVE_WARM_PIPE'] == '1'
        assert runtime.processes == [launch.return_value]
        assert admin.post(URL, json={'language': 'en'}).status_code == 409
        assert admin.post(URL, json=command).json == {'success': True}
        launch.assert_called_once()
        process = launch.return_value
    process.terminate.assert_called_once_with()
    process.wait.assert_called_once_with(timeout=5)


def launcher_for_test(tmp_path):
    helper = tmp_path / 'native_overlay.py'
    helper.write_text('raise AssertionError("This test never executes the helper")', encoding='utf-8')
    return native_launcher.NativeLauncher(
        helper, tmp_path, None, threading.Event(), threading.RLock(), [],
        server_id='local', authorize=Mock(side_effect=AssertionError('No project token')),
    )


def test_launch_coalescing_ownership_reopen_crash_and_shutdown(tmp_path):
    launcher = launcher_for_test(tmp_path)
    with windows_launcher() as launch, patch.object(native_launcher, 'time', SimpleNamespace(monotonic=Mock())) as clock:
        sent = threading.Event()
        child = launch.return_value
        child.stdin.write.side_effect = lambda value: (sent.set(), len(value))[1]
        clock.monotonic.return_value = 10
        launcher.start_luna('en', actor_id=1)
        for _ in range(30):
            launcher.start_luna('en', actor_id=1)
        child.stdin.write.assert_not_called()
        clock.monotonic.return_value = 12
        with pytest.raises(EditError) as changed:
            launcher.start_luna('en', actor_id=2)
        assert changed.value.code == 'conflict'
        launcher.start_luna('en', actor_id=1)
        assert sent.wait(3)
        child.stdin.write.assert_called_once_with(b'SHOW\n')
        launch.assert_called_once()
        child.poll.return_value = 0
        with pytest.raises(EditError) as limited:
            launcher.start_luna('en', actor_id=1)
        assert limited.value.code == 'limit'
        assert launcher.processes == []
        clock.monotonic.return_value = 15
        replacement = Mock()
        replacement.poll.return_value = None
        launch.return_value = replacement
        launcher.start_luna('en', actor_id=2)
        assert launcher.processes == [replacement]
        launcher.closing.set()
        with pytest.raises(EditError) as stopped:
            launcher.start_luna('en', actor_id=2)
        assert stopped.value.code == 'unavailable'
        assert launch.call_count == 2


def test_helper_unavailable_no_path_leak_or_retry_storm(tmp_path):
    launcher = launcher_for_test(tmp_path)
    with windows_launcher() as launch:
        with pytest.raises(EditError) as invalid:
            launcher.start_luna('--launch', actor_id=1)
        assert invalid.value.code == 'invalid'
        launch.assert_not_called()
        launch.side_effect = OSError(str(Path(tmp_path) / 'private'))
        with pytest.raises(EditError) as failed:
            launcher.start_luna('pl', actor_id=1)
        assert failed.value.code == 'unavailable'
        assert 'private' not in str(failed.value)
        with pytest.raises(EditError) as blocked:
            launcher.start_luna('pl', actor_id=1)
        assert blocked.value.code == 'limit'
        launch.assert_called_once()
