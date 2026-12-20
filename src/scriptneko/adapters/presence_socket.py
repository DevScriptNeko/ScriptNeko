"""Socket.IO transport: explicit v1 ACKs; no presence state or SQL here."""
import sqlite3
from flask import request, session
from scriptneko.services.edits import EditError


def install(socketio, presence, report, stopping):
    def connect(auth=None):
        if stopping():
            return False
        from scriptneko.services.browser_transport import has_private_authority, protected_transport
        if has_private_authority(session) and not protected_transport(
                secure=request.is_secure, peer=request.remote_addr, host=request.host_url, headers=request.headers):
            return False
        try:
            presence.connect(request.sid, dict(session))
        except (EditError, sqlite3.Error):
            return False

    def command(operation):
        def handler(body=None):
            if stopping():
                return dict(success=False,code='unavailable',error='Server is stopping')
            try:
                presence.command(request.sid)
                return operation(request.sid, body)
            except EditError as error:
                return dict(success=False, code=error.code, error=str(error))
            except Exception:
                report('presence_command_unavailable')
                return dict(success=False, code='unavailable', error='Presence unavailable')
        return handler

    def disconnect(reason=None):
        presence.disconnect(request.sid)

    socketio.on_event('connect', connect)
    socketio.on_event('disconnect', disconnect)
    for event, operation in (
        ('presence.v1.join',presence.join), ('presence.v1.select',presence.selected),
        ('presence.v1.wave',presence.wave), ('account.v1.subscribe',presence.subscribe_account),
    ):
        socketio.on_event(event, command(operation))
