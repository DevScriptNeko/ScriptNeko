"""Native discovery, canonical state and invalidation stream (no dialogue SSE)."""
import sqlite3
from flask import Blueprint, Response, current_app, jsonify, stream_with_context
from scriptneko.services.edits import EditError
from .local_device import authorize, device_endpoint, query

native_reads_bp = Blueprint('native_reads_v1', __name__, url_prefix='/api/v1/local-device')


@native_reads_bp.get('/projects/<project_id>/native/handshake')
@device_endpoint
def handshake(project_id):
    query()
    project, user = authorize(project_id)
    return jsonify(success=True, api_version=2, server_id=current_app.extensions['scriptneko'].server_id,
                   project_id=project.id, actor_id=user['id'], project_name=project.public()['name'])


@native_reads_bp.get('/projects/<project_id>/native/state')
@device_endpoint
def state(project_id):
    project, user = authorize(project_id)
    args = query({'index'})
    runtime = current_app.extensions['scriptneko']
    result = runtime.native_reads.state(project, args.get('index'))
    result['spelling'] = runtime.spelling_settings.native_snapshot(user['id'])
    return jsonify(result)


@native_reads_bp.get('/projects/<project_id>/native/events')
@device_endpoint
def events(project_id):
    project, user = authorize(project_id)
    query()
    runtime = current_app.extensions['scriptneko']

    @stream_with_context
    def generate():
        try:
            # Subscribe before the initial invalidation. Every reconnect reloads
            # state, including changes that happened while no listener existed.
            version = runtime.native_events.version(project.id, user['id'])
            authorize(project_id)
            yield 'retry: 1500\n\n'
            authorize(project_id)
            yield f'data: {version}\n\n'
            while not runtime.closing.is_set():
                changed, version = runtime.native_events.wait(project.id, version, user['id'])
                authorize(project_id)
                yield f'data: {version}\n\n' if changed else ': keepalive\n\n'
        except (EditError, sqlite3.Error):
            # Headers have been sent; close rather than mixing JSON into SSE.
            return

    return Response(generate(), mimetype='text/event-stream', headers={
        'Cache-Control':'no-cache, no-transform', 'X-Accel-Buffering':'no'})
