"""Two-client HTTPS acceptance on NEW synthetic data, using an owned nginx process.

Run on Linux with the project's server environment, nginx and openssl available.
No system service, trust-store change, external provider or existing installation.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import socket
import subprocess
import sys
import threading
import time

import requests
import socketio

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src'), str(ROOT)]

from bootstrap_admin import bootstrap
from source_snapshot import source_files
from verify_restart import process_tree, verify_port_released
from scriptneko import create_app
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.services.edits import Actor


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def free_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


def wait_port_released(port, timeout=5):
    # Killing a POSIX process group is asynchronous for its descendants.
    deadline = time.monotonic() + timeout
    while True:
        try:
            verify_port_released(port)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.02)


def seed(data, password):
    data.mkdir()
    (data / 'game_templates').mkdir()
    (data / 'game_templates/tls.json').write_text(json.dumps({'schema_version': 2,
        'name': 'tls', 'description': 'Synthetic TLS fixture', 'file_extension': '.json',
        'template_type': 'json', 'config': {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}},
    }), encoding='utf-8')
    (data / 'config.json').write_text(json.dumps({
        'PLUGINS': {'gemini': {'enabled': False}}, 'SESSION_COOKIE_SECURE': True,
        'TRUSTED_PROXY_NETWORKS': ['127.0.0.1/32'],
    }), encoding='utf-8')
    admin_id = bootstrap('tls-admin', password, data)
    app = create_app(data, environ={})
    runtime = app.extensions['scriptneko']
    try:
        with runtime.context():
            member = runtime.accounts.create(admin_id, 'tls-member', password)
            project = runtime.projects.create(admin_id, {'name': 'TLS fixture', 'folder': 'Synthetic',
                                                        'templates': ['tls']})
            other = runtime.projects.create(admin_id, {'name': 'Private fixture', 'folder': 'Other'})
            runtime.projects.assign(admin_id, project['id'], member['id'], roles=['editor'])
            (data / 'projects/Synthetic/dialogue.json').write_text(json.dumps({
                'entries': [{'id': 'one', 'text': 'Synthetic TLS dialogue'}],
            }), encoding='utf-8')
            runtime.review_documents.prepare(Actor(admin_id), project['id'], {'source_key': 'dialogue.json'})
            entry = runtime.editing.entries(project['id'])[0]
            return dict(admin_id=admin_id, member_id=member['id'], project_id=project['id'],
                        other_id=other['id'], entry=entry)
    finally:
        runtime.close()


def login(client, base, username, password):
    def refresh(path):
        page = client.get(base + path, timeout=10)
        require(page.status_code == 200, 'Login page unavailable')
        token = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
        require(token is not None, 'CSRF token missing from page')
        client.headers.update({'X-CSRF-Token': token.group(1), 'Origin': base})
    refresh('/login')
    response = client.post(base + '/api/v1/session/login', json={
        'username': username, 'password': password, 'challenges': {},
    }, timeout=10)
    require(response.status_code == 200 and response.json()['success'], 'Real login failed')
    cookie = response.headers.get('Set-Cookie', '')
    require(all(value in cookie for value in ('Secure', 'HttpOnly', 'SameSite=Lax')), 'Cookie flags missing')
    refresh('/')


def wait_ready(client, base, processes):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        require(all(p.poll() is None for p in processes), 'Server/proxy exited during startup')
        try:
            response = client.get(base + '/healthz', timeout=2)
            if response.status_code == 200 and response.json().get('status') == 'ready':
                return
        except requests.RequestException:
            pass
        time.sleep(.2)
    raise TimeoutError('HTTPS server did not become ready')


def expect_event(events, revision, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            event = events.get(timeout=max(.01, deadline - time.monotonic()))
        except queue.Empty:
            break
        if event.get('revision') == revision:
            return event
    raise AssertionError(f'Missing realtime edit revision {revision}')


def validated_idle(seconds):
    if type(seconds) is not int or not 30 <= seconds <= 3600:
        raise ValueError('Use 30–3600 idle seconds')
    return seconds


def exercise(stack, base, cert, fixture, password, steps, *, idle_seconds=30):
    validated_idle(idle_seconds)
    def session():
        client = stack.enter_context(requests.Session())
        client.trust_env = False
        client.verify = str(cert)
        return client

    admin, member = session(), session()
    login(admin, base, 'tls-admin', password)
    login(member, base, 'tls-member', password)
    require(admin.cookies.get('session') != member.cookies.get('session'), 'Sessions are not independent')
    steps.append('two_real_logins_secure_httponly_samesite_cookies')
    project, entry = fixture['project_id'], fixture['entry']
    documents = f'/api/v1/projects/{project}/documents/{entry["document_id"]}/entries'
    edit_url = base + documents + '/' + str(entry['id'])

    def body(revision, text):
        return dict(expected_revision=revision, operation_id=secrets.token_hex(16), changes={'target_text': text})

    def current(client):
        response = client.get(base + documents, timeout=5)
        require(response.status_code == 200, 'Entry read failed')
        return response.json()['dialogues'][0]

    def patch(client, command, **kwargs):
        return client.patch(edit_url, json=command, timeout=10, **kwargs)

    for headers in ({'X-CSRF-Token': None}, {'Origin': 'https://untrusted.invalid'},
                    {'Sec-Fetch-Site': 'cross-site'}):
        require(patch(member, body(entry['revision'], 'Rejected'), headers=headers).status_code == 403,
                'Unsafe mutation accepted')
    require(current(member)['revision'] == entry['revision'], 'Rejected request changed entry')
    for client in (admin, member):
        require(client.get(base + f'/api/v1/local-device/projects/{project}/native/handshake', timeout=5).status_code == 403,
                'Team exposed Local Device')
    require(member.get(base + '/api/v1/operations/support', timeout=5).status_code == 403, 'Member accessed operations')
    require(member.get(base + f'/api/v1/projects/{fixture["other_id"]}/dialogue-search?q=Synthetic',
                       timeout=5).status_code == 403, 'Member read a foreign project')
    steps.append('csrf_origin_admin_and_project_boundaries_team_native_disabled')

    def connect(client):
        transport = session()  # Socket polling and REST do not share mutable Session state.
        transport.cookies.update(client.cookies)
        live = socketio.Client(http_session=transport, reconnection=False, request_timeout=5)
        events = queue.Queue()
        live.on('entry_updated', events.put)
        stack.callback(live.disconnect)
        live.connect(base, headers={'Origin': base}, transports=['polling'], wait_timeout=10)
        joined = live.call('presence.v1.join', {'project_id': project}, timeout=10)
        require(joined.get('success'), 'Project socket join rejected')
        return live, events, joined

    a_live, a_events, _ = connect(admin)
    m_live, m_events, joined = connect(member)
    require({u['user_id'] for u in joined['snapshot']['users']} == {fixture['admin_id'], fixture['member_id']},
            'Independent presence identities missing')
    require(not m_live.call('presence.v1.join', {'project_id': fixture['other_id']}, timeout=5)['success'],
            'Foreign project socket join accepted')
    steps.append('two_tls_polling_clients_presence_and_socket_acl')
    # Cross the default 25-second ping interval through the deployed proxy.
    idle_started = time.monotonic()
    time.sleep(idle_seconds)
    idle_elapsed = time.monotonic() - idle_started
    for live in (a_live, m_live):
        require(live.connected and live.call('account.v1.subscribe', {}, timeout=5)['success'],
                'Idle connection did not survive proxy heartbeat')
    steps.append('idle_polling_survives_heartbeat_through_tls_proxy')

    commands = [body(entry['revision'], 'Administrator: zażółć 🐈'), body(entry['revision'], 'Translator: gęślą jaźń')]
    clients = [admin, member]
    barrier = threading.Barrier(2)

    def race(index):
        barrier.wait(timeout=5)
        return patch(clients[index], commands[index], headers={
            'X-Forwarded-Proto': 'http', 'X-Forwarded-For': '203.0.113.20',
            'X-Forwarded-Host': 'untrusted.invalid',
        })

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(race, range(2)))
    require(sorted(r.status_code for r in responses) == [200, 409], 'Concurrent edits did not produce one conflict')
    winner = next(i for i, r in enumerate(responses) if r.status_code == 200)
    saved = responses[winner].json()['entries'][0]
    require(saved['revision'] == entry['revision'] + 1, 'Race committed multiple revisions')
    require(saved['last_edited_by'] == (fixture['admin_id'] if winner == 0 else fixture['member_id']), 'Wrong audit identity')
    require(saved['last_edited_ip'] == '127.0.0.1', 'Forged client address entered audit')
    require(responses[1-winner].json()['current']['target_text'] == saved['target_text'], 'Conflict omitted current text')
    require(patch(clients[winner], commands[winner]).json() == responses[winner].json(), 'Retry lost command receipt')
    for events in (a_events, m_events):
        require(expect_event(events, saved['revision'])['target_text'] == saved['target_text'], 'Realtime text differs')
    require(current(member)['target_text'] == saved['target_text'], 'Read differs from saved race winner')
    steps.append('concurrent_cas_conflict_idempotent_retry_audit_and_live_delivery')

    m_live.disconnect()
    command = body(saved['revision'], 'Zapis podczas rozłączenia — odzyskany po HTTPS')
    response = patch(admin, command)
    require(response.status_code == 200, 'Disconnected edit failed')
    saved = response.json()['entries'][0]
    expect_event(a_events, saved['revision'])
    m_live, m_events, rejoined = connect(member)
    require(rejoined['subscription_id'] != joined['subscription_id'], 'Reconnect reused subscription')
    require(current(member)['target_text'] == command['changes']['target_text'], 'Reconnect read did not catch up')
    response = patch(member, body(saved['revision'], 'Po ponownym połączeniu'))
    require(response.status_code == 200, 'Reconnected client cannot write')
    saved = response.json()['entries'][0]
    for events in (a_events, m_events):
        expect_event(events, saved['revision'])
    steps.append('disconnect_edit_reconnect_http_catchup_and_resumed_delivery')

    roles_url = base + f'/api/v1/projects/{project}/members/{fixture["member_id"]}/roles'
    require(admin.put(roles_url, json={'roles': []}, timeout=5).status_code == 200, 'Revoke failed')
    require(member.get(base + documents, timeout=5).status_code == 403, 'Revoked session still reads')
    require(patch(member, body(saved['revision'], 'Forbidden')).status_code == 403, 'Revoked session still writes')
    require(not m_live.call('presence.v1.join', {'project_id': project}, timeout=5)['success'], 'Revoked socket still joins')
    selection = dict(project_id=project, subscription_id=rejoined['subscription_id'], selection_revision=1,
                     document_id=entry['document_id'], entry_id=entry['id'])
    require(not m_live.call('presence.v1.select', selection, timeout=5)['success'], 'Revoked socket still selects')
    response = patch(admin, body(saved['revision'], 'Prywatna zmiana po odebraniu dostępu'))
    require(response.status_code == 200, 'Admin edit after revoke failed')
    saved = response.json()['entries'][0]
    expect_event(a_events, saved['revision'])  # Prove the outbox actually delivered the new event.
    require(m_live.call('account.v1.subscribe', {}, timeout=5)['success'], 'Revoked project test lost entire session')
    try:
        expect_event(m_events, saved['revision'], timeout=1)
    except AssertionError:
        pass
    else:
        raise AssertionError('Revoked socket received private edit')
    require(current(admin)['target_text'] == saved['target_text'], 'Final state incorrect')
    steps.append('active_session_revoke_blocks_reads_writes_socket_commands_and_new_events')
    return dict(idle_seconds=idle_seconds, idle_elapsed_seconds=idle_elapsed)


def verify(output, nginx, *, prepare=seed, scenario=exercise, scope='two synthetic HTTPS clients'):
    if sys.platform != 'linux':
        raise ValueError('Run this nginx acceptance on Linux/WSL')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    result = {'status': 'failed', 'platform': sys.platform, 'steps': [], 'scope': scope}
    started = time.monotonic()
    ports = []
    data = output / 'synthetic data'
    try:
        result['source_hashes'] = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                   for p in source_files(ROOT)}
        result['python'] = sys.version
        result['nginx'] = subprocess.run([nginx, '-v'], capture_output=True, text=True, check=True).stderr.strip()
        password = secrets.token_urlsafe(32)
        fixture = prepare(data, password)
        cert, key = output / 'localhost.crt', output / 'localhost.key'
        with (output / 'openssl.log').open('xb') as log:
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2',
                '-subj', '/CN=ScriptNeko synthetic TLS', '-addext', 'subjectAltName=IP:127.0.0.1',
                '-keyout', str(key), '-out', str(cert)], stdout=log, stderr=log, check=True, timeout=30)
        key.chmod(0o600)
        upstream, public = free_port(), free_port()
        require(upstream != public, 'Port allocation collision; rerun in a new output directory')
        ports = [upstream, public]
        result['ports'] = ports
        # All nginx paths are relative to its private prefix, avoiding config-path quoting.
        (output / 'nginx.conf').write_text(f'''
daemon off;
worker_processes 1;
pid nginx.pid;
error_log error.log;
events {{ worker_connections 128; }}
http {{
    access_log off;
    client_body_temp_path client_temp;
    proxy_temp_path proxy_temp;
    fastcgi_temp_path fastcgi_temp;
    uwsgi_temp_path uwsgi_temp;
    scgi_temp_path scgi_temp;
    server {{
        listen 127.0.0.1:{public} ssl;
        ssl_certificate localhost.crt;
        ssl_certificate_key localhost.key;
        ssl_protocols TLSv1.2 TLSv1.3;
        location / {{
            proxy_pass http://127.0.0.1:{upstream};
            proxy_http_version 1.1;
            proxy_set_header Host $http_host;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header X-Forwarded-Host "";
            proxy_set_header Forwarded "";
            proxy_set_header Connection "";
            proxy_buffering off;
            proxy_read_timeout 65s;
        }}
    }}
}}
''', encoding='utf-8')
        environment = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'SCRIPTNEKO_', 'UV_'))}
        environment['PYTHONIOENCODING'] = 'utf-8'
        app_command = [sys.executable, str(ROOT / 'app.py'), '--data-dir', str(data),
                       '--host', '127.0.0.1', '--port', str(upstream), '--profile', 'team']
        proxy_command = [nginx, '-p', str(output) + '/', '-c', 'nginx.conf', '-e', 'stderr']
        with ExitStack() as stack:
            processes = []
            for name, command in (('app', app_command), ('nginx', proxy_command)):
                log = stack.enter_context((output / (name + '.log')).open('xb'))
                processes.append(stack.enter_context(process_tree(sys.executable, command, cwd=ROOT, env=environment, log=log)))
            client = stack.enter_context(requests.Session())
            client.trust_env, client.verify = False, str(cert)
            base = f'https://127.0.0.1:{public}'
            wait_ready(client, base, processes)
            result['steps'].append('team_process_nginx_tls_verified_ready')
            with requests.Session() as untrusted:
                untrusted.trust_env = False
                try:
                    untrusted.get(base + '/healthz', timeout=5)
                except requests.exceptions.SSLError:
                    result['steps'].append('untrusted_certificate_rejected')
                else:
                    raise AssertionError('TLS certificate verification was bypassed')
            outcome = scenario(stack, base, cert, fixture, password, result['steps'])
            if outcome is not None:
                result['scenario'] = outcome
        result['status'] = 'passed'
    except Exception as error:
        result['error_type'] = type(error).__name__
        # Only our assertion messages are safe to publish, never HTTP bodies/passwords.
        if isinstance(error, AssertionError):
            result['check_failed'] = str(error)
    finally:
        try:
            for port in ports:
                wait_port_released(port)
            if data.exists():
                with DataDirectoryLock(data):
                    pass
            result['cleanup'] = 'ports_and_data_lock_released'
        except Exception as error:
            result['status'], result['cleanup_error'] = 'failed', type(error).__name__
            result['cleanup_errno'] = getattr(error, 'errno', None)
        result['duration_seconds'] = round(time.monotonic() - started, 3)
        (output / 'receipt.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'source_hashes'}, indent=2))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New evidence directory; never existing installation data')
    parser.add_argument('--nginx', default='nginx', help='nginx executable (may be extracted from a distro package)')
    parser.add_argument('--idle-seconds', default=30, type=lambda raw: validated_idle(int(raw)),
                        help='30–3600 seconds without application commands; polling heartbeats continue')
    args = parser.parse_args()
    sys.exit(verify(args.output, args.nginx, scenario=partial(exercise, idle_seconds=args.idle_seconds)))
