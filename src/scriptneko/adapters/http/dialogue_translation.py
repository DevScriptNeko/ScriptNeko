"""Session identity only; the use case owns authorization and provider dispatch."""

import sqlite3
from flask import Blueprint, current_app, request, session
from scriptneko.services.projects import ProjectError
from .projects import authenticated

dialogue_translation_bp = Blueprint(
    "dialogue_translation_v1", __name__, url_prefix="/api/v1/projects"
)


@dialogue_translation_bp.post("/<project_id>/translation-suggestions")
@authenticated
def suggest(project_id):
    if request.args:
        raise ProjectError("invalid", "Query parameters are not supported")
    try:
        return current_app.extensions["scriptneko"].dialogue_translation.suggest(
            session.get("user_id"), project_id, request.get_json(silent=True)
        )
    except sqlite3.Error as error:
        raise ProjectError("unavailable", "Project database unavailable") from error
