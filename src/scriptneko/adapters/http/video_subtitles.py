# SPDX-License-Identifier: GPL-3.0-only
"""Session-authenticated, CSRF protected manual subtitle endpoints."""

from contextlib import ExitStack
from functools import wraps
import json
import sqlite3

from flask import Blueprint, Response, current_app, jsonify, request, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.http import parse_range_header

from scriptneko.services.edits import Actor, EditError
from scriptneko.services.video_subtitles import MAX_JSON

video_subtitles_bp = Blueprint(
    "video_subtitles", __name__, url_prefix="/api/v1/projects"
)
BASE = "/<project_id>/video-subtitles"
STATUS = dict(
    sign_in_required=401,
    forbidden=403,
    not_found=404,
    conflict=409,
    too_large=413,
    unavailable=503,
)


@video_subtitles_bp.before_app_request
def limit():
    if request.blueprint == video_subtitles_bp.name:
        request.max_content_length = MAX_JSON


@video_subtitles_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return dict(
        success=False, code="too_large", error="Subtitle request exceeds limit"
    ), 413


def authorized(fn):
    @wraps(fn)
    def handle(project_id, **parts):
        actor = Actor(session.get("user_id"))
        service = current_app.extensions["scriptneko"].video_subtitles
        try:
            service.authorize(actor, project_id, request.method in ("PUT", "DELETE"))
            if request.args:
                raise EditError("invalid", "Unsupported subtitle query")
            result = fn(service, actor, project_id, **parts)
            return result if isinstance(result, Response) else jsonify(result)
        except EditError as exc:
            return dict(success=False, code=exc.code, error=str(exc)), STATUS.get(
                exc.code, 400
            )
        except sqlite3.Error:
            return dict(
                success=False, code="unavailable", error="Subtitle storage unavailable"
            ), 503

    handle._access_policy = "authenticated-service"
    handle._authorizes_before_body = True
    return handle


def command():
    if not request.is_json:
        raise EditError("invalid", "Expected subtitle JSON")

    def unique(pairs):
        value = dict(pairs)
        if len(pairs) != len(value):
            raise ValueError()
        return value

    def reject_constant(_):
        raise ValueError()

    try:
        return json.loads(
            request.get_data().decode("utf-8"),
            object_pairs_hook=unique,
            parse_constant=reject_constant,
        )
    except ValueError, RecursionError:
        raise EditError(
            "invalid", "Expected valid subtitle JSON with unique properties"
        ) from None


@video_subtitles_bp.route(BASE, methods=["GET", "PUT"])
@authorized
def collection(service, actor, project_id):
    if request.method == "PUT":
        return service.save(actor, project_id, command())
    local = current_app.extensions["scriptneko"].direct_loopback()
    result = service.index(actor, project_id, local=local)
    for video in result["videos"]:
        video["url"] = url_for(
            ".media", project_id=project_id, identity=video.pop("id")
        )
    return result


@video_subtitles_bp.route(BASE + "/<identity>", methods=["GET", "DELETE"])
@authorized
def item(service, actor, project_id, identity):
    if request.method == "DELETE":
        return service.delete(actor, project_id, identity, command())
    return service.detail(actor, project_id, identity)


@video_subtitles_bp.get(BASE + "/media/<identity>")
@authorized
def media(service, actor, project_id, identity):
    with ExitStack() as stack:
        local = current_app.extensions["scriptneko"].direct_loopback()
        f, size, mime = service.open_media(actor, project_id, identity, stack, local=local)
        headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        }
        start, end, status = 0, size, 200
        if (
            request.method == "GET"
            and "Range" in request.headers
            and "If-Range" not in request.headers
        ):
            parsed = parse_range_header(request.headers["Range"])
            interval = parsed.range_for_length(size) if parsed else None
            if interval is None:
                headers["Content-Range"] = f"bytes */{size}"
                return Response(status=416, headers=headers)
            start, end = interval
            status = 206
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
        f.seek(start)
        headers["Content-Length"] = str(end - start)
        if request.method == "HEAD":
            return Response(status=status, headers=headers, mimetype=mime)

        def blocks():
            with lease:
                remaining = end - start
                while remaining:
                    data = f.read(min(remaining, 256 * 1024))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        response = Response(blocks(), status=status, headers=headers, mimetype=mime)
        lease = stack.pop_all()
        response.call_on_close(lease.close)
        return response
