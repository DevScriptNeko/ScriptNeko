"""Binary project exports using the same scoped session boundary as editor APIs."""

from flask import Blueprint, request, send_file
from werkzeug.utils import secure_filename
from scriptneko.services.edits import EditError
from .project_session import project_session

project_exports_bp = Blueprint(
    "project_exports_v1", __name__, url_prefix="/api/v1/projects"
)


@project_exports_bp.get("/<project_id>/exports/<kind>")
@project_session("project_exports")
def download(service, actor, project_id, kind):
    if request.args:
        raise EditError("invalid", "Unsupported query")
    archive, folder = service.build(actor, project_id, kind)
    try:
        response = send_file(
            archive,
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"{secure_filename(folder) or 'output'}_{kind}.zip",
            conditional=False,
            etag=False,
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.call_on_close(archive.close)
        return response
    except BaseException:
        archive.close()
        raise
