"""Best-effort invalidation hints, always invoked after durable publication.

Realtime delivery is not part of a translation command's receipt or a provider
attempt. A disconnected transport must never turn saved output into a retry.
"""

import logging


def ignore_translation_change(project_id, job_id, *, batch_id=None, area="workspace"):
    """Default port for headless services without a realtime transport."""


def notify_translation(publish, project_id, job_id, *, batch_id=None, area="workspace"):
    try:
        publish(project_id, job_id, batch_id=batch_id, area=area)
    except Exception:
        # Never log exception text: arbitrary transport/plugin errors may carry
        # credentials or private content. Even a failing log sink is non-fatal.
        try:
            logging.getLogger(__name__).warning("translation_hint_unavailable")
        except Exception:
            pass


def notify_projects(publish, jobs):
    """One workspace hint per affected project for atomic bulk commands."""
    projects = {}
    for job in jobs:
        projects.setdefault(job["project_id"], job["id"])
    for project_id, job_id in projects.items():
        notify_translation(publish, project_id, job_id)
